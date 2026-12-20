"""Front de démonstration SARA : appelle le CBS, GIMAC et Maviance à travers WireMock.

Bibliothèque standard uniquement. Configuration par variables d'environnement (voir docker-compose.yml).
"""
import json
import os
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse

HERE = Path(__file__).parent
PARTNERS = {
    "cbs": {"label": "CBS / Amplitude",
            "via": os.environ.get("CBS_URL", "http://wm-cbs:8080"),
            "direct": os.environ.get("CBS_DIRECT", "http://cbs:8000")},
    "gimac": {"label": "GIMAC",
              "via": os.environ.get("GIMAC_URL", "http://wm-gimac:8080"),
              "direct": os.environ.get("GIMAC_DIRECT", "http://gimac:8000")},
    "maviance": {"label": "Maviance",
                 "via": os.environ.get("MAVIANCE_URL", "http://wm-maviance:8080"),
                 "direct": os.environ.get("MAVIANCE_DIRECT", "http://maviance:8000")},
}
GIMAC_BASE = "/stdendpointfacade/v1/external"
LOG = []


def ping(url, timeout=0.8):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


def mode(key):
    p = PARTNERS[key]
    if not ping(p["via"] + "/__admin/health"):
        return "wiremock_down"
    return "real" if ping(p["direct"] + "/health") else "simulated"


class CallError(Exception):
    def __init__(self, status, body):
        super().__init__(status)
        self.status, self.body = status, body


def call(key, method, path, data=None, token=None, form=False):
    """Appel HTTP vers un partenaire, toujours à travers son WireMock, tracé dans le journal."""
    url = PARTNERS[key]["via"] + path
    headers = {}
    payload = None
    if data is not None:
        if form:
            payload = urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            payload = json.dumps(data, sort_keys=True).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=payload, method=method, headers=headers)
    t0 = time.time()
    m = mode(key)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            status, body = r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            body = json.loads(raw)
        except Exception:
            # Réponse non JSON : en mode simulé, c'est WireMock qui n'a aucune réponse enregistrée pour cet appel
            if m == "simulated":
                body = {"error": "aucune réponse enregistrée pour cet appel : WireMock ne peut pas le rejouer"}
            else:
                body = {"error": raw.decode(errors="replace")[:200]}
        status = e.code
    except Exception as e:
        status, body = 0, {"error": f"injoignable : {e}"}
    LOG.insert(0, {"time": time.strftime("%H:%M:%S"), "partner": PARTNERS[key]["label"], "method": method,
                   "path": path, "status": status, "ms": int((time.time() - t0) * 1000), "mode": m})
    del LOG[40:]
    if not 200 <= status < 300:
        raise CallError(status, body)
    return body


# --- Parcours métier de la démo ---------------------------------------------------------

def customer(cid):
    tok = call("cbs", "POST", "/amplitude/oauth/token",
               {"grant_type": "client_credentials", "client_id": "sara-demo", "client_secret": "demo"}, form=True)
    return call("cbs", "GET", f"/rest/customers/v1/{cid}", token=tok["access_token"])


def transfer(wallet, institution, amount):
    tok = call("gimac", "POST", GIMAC_BASE + "/oauth/token",
               {"grant_type": "password", "username": "sara-demo", "password": "demo"}, form=True)
    t = call("gimac", "POST", GIMAC_BASE + "/transfers",
             {"amount": amount, "currency": "XAF", "receiverWallet": wallet, "receiverInstitution": institution},
             token=tok["access_token"])
    s = call("gimac", "GET", f"{GIMAC_BASE}/transfers/{t['reference']}", token=tok["access_token"])
    return {**t, "finalState": s.get("state")}


def bill(service, contract, phone, amount):
    call("maviance", "GET", "/s3p/v2/ping")
    q = call("maviance", "POST", "/s3p/v2/quotestd", {"payItemId": service, "amount": amount})
    # trid déterministe : le même paiement produit la même requête, donc WireMock peut la rejouer
    trid = f"SARA-DEMO-{contract}-{int(amount)}"
    p = call("maviance", "POST", "/s3p/v2/collectstd",
             {"quoteId": q["quoteId"], "customerPhonenumber": phone, "serviceNumber": contract, "trid": trid})
    v = call("maviance", "GET", f"/s3p/v2/verifytx?ptn={p['ptn']}")
    return {**p, "fees": q["priceLocalCur"] - q["amountLocalCur"], "verified": bool(v)}


class Front(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self.send(200, (HERE / "static" / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/status":
            return self.send(200, {k: {"label": p["label"], "mode": mode(k)} for k, p in PARTNERS.items()})
        if path == "/api/log":
            return self.send(200, LOG)
        self.send(404, {"error": "introuvable"})

    def do_POST(self):
        path = urlparse(self.path).path
        b = self.read_json()
        try:
            if path == "/api/customer":
                return self.send(200, customer(str(b.get("id", "")).strip()))
            if path == "/api/transfer":
                return self.send(200, transfer(b["wallet"], b["institution"], float(b["amount"])))
            if path == "/api/bill":
                return self.send(200, bill(b["service"], b["contract"], b["phone"], float(b["amount"])))
            if path == "/api/log/clear":
                LOG.clear()
                return self.send(200, {"ok": True})
        except CallError as e:
            return self.send(502, {"status": e.status, "detail": e.body})
        except (KeyError, ValueError) as e:
            return self.send(400, {"error": f"champ manquant ou invalide : {e}"})
        self.send(404, {"error": "introuvable"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print(f"Front SARA démo : http://0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Front).serve_forever()
