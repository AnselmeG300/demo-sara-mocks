"""Capture automatique et bascule réel / simulé, pour chaque WireMock (bibliothèque standard uniquement).

Toutes les INTERVAL secondes, pour chaque partenaire :
1. Bascule : partenaire disponible -> le relais passe devant les réponses enregistrées (priorité 2) ;
   partenaire indisponible -> les réponses enregistrées passent devant (relais en priorité 10).
2. Capture : les appels relayés au vrai partenaire, sauf les 5xx et les échecs réseau, deviennent des réponses
   enregistrées. Une réponse déjà enregistrée pour la même requête (méthode, URL, contenu) est remplacée :
   il n'y a toujours qu'une version, la dernière réponse réelle.
Les scénarios (priorité 1) passent toujours devant tout le reste.
"""
import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

INTERVAL = int(os.environ.get("INTERVAL", "10"))
PARTNERS = [p.strip() for p in os.environ.get("PARTNERS", "cbs,gimac,maviance").split(",")]
UP, DOWN = 2, 10
STATE = {}     # état affiché par l'interface web (port UI_PORT)
PAUSED = {"v": False}


def http(method, url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def alive(url):
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status < 500
    except Exception:
        return False


def body_key(text):
    if not text:
        return ""
    try:
        return json.dumps(json.loads(text), sort_keys=True)
    except Exception:
        return text


def stub_signature(stub):
    rq = stub.get("request", {})
    body = ""
    for bp in rq.get("bodyPatterns", []):
        v = bp.get("equalToJson", bp.get("equalTo", ""))
        body = json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else body_key(v)
    return (rq.get("method", "ANY"), rq.get("url") or rq.get("urlPath") or "", body)


class Partner:
    def __init__(self, name):
        up = name.upper()
        self.name = name
        self.wm = os.environ.get(f"{up}_WM", f"http://wm-{name}:8080")
        self.direct = os.environ.get(f"{up}_DIRECT", f"http://{name}:8000")
        self.dir = Path(os.environ.get("WIREMOCK_DIR", "/wiremock")) / name / "mappings"
        self.relay = self.dir / "00-relais-vers-le-vrai-service.json"

    def log(self, msg):
        print(f"[{time.strftime('%H:%M:%S')}] {self.name}: {msg}", flush=True)

    def switch(self):
        up = alive(self.direct + "/health")
        wm_up = alive(self.wm + "/__admin/health")
        want = UP if up else DOWN
        st = STATE.setdefault(self.name, {"captured": 0, "last": "-"})
        st.update(partner_up=up, wm_up=wm_up, checked=time.strftime("%H:%M:%S"),
                  recorded=len([f for f in self.dir.glob("*.json") if not f.name.startswith(("00-", "01-", "02-", "99-"))]),
                  scenarios=[f.name[12:-5] for f in self.dir.glob("99-scenario-*.json")])
        stub = json.loads(self.relay.read_text())
        if stub.get("priority") != want:
            stub["priority"] = want
            self.relay.write_text(json.dumps(stub, indent=2, ensure_ascii=False))
            http("POST", self.wm + "/__admin/mappings/reset")
            self.log("partenaire disponible : le relais passe devant" if want == UP
                     else "partenaire indisponible : WireMock rejoue les réponses enregistrées")

    def capture(self):
        events = http("GET", self.wm + "/__admin/requests").get("requests", [])
        keep, done = {}, []
        for ev in events:
            done.append(ev["id"])
            proxied = "proxyBaseUrl" in (ev.get("responseDefinition") or {})
            status = (ev.get("response") or {}).get("status", 0)
            if not proxied or status == 0 or status >= 500:
                continue                       # pas relayé, échec réseau ou 5xx : ignoré
            rq = ev["request"]
            if "/oauth/token" in rq["url"]:
                continue                       # tokens jamais enregistrés (secrets) : stub 01-token-fictif.json
            sig = (rq["method"], rq["url"], body_key(rq.get("body", "")))
            keep[sig] = ev["id"]               # pour une même requête, on garde l'appel le plus récent
        if keep:
            for f in self.dir.glob("*.json"):
                if f.name.startswith(("00-", "01-", "02-", "99-")):
                    continue
                try:
                    if stub_signature(json.loads(f.read_text())) in keep:
                        f.unlink()             # ancienne version remplacée
                except Exception:
                    pass
            http("POST", self.wm + "/__admin/recordings/snapshot",
                 {"persist": True, "repeatsAsScenarios": False, "filters": {"ids": list(keep.values())}})
            http("POST", self.wm + "/__admin/mappings/reset")
            self.log(f"{len(keep)} réponse(s) enregistrée(s) ou mise(s) à jour")
            st = STATE[self.name]
            st["captured"] += len(keep)
            st["last"] = time.strftime("%H:%M:%S")
        for i in done:
            http("DELETE", f"{self.wm}/__admin/requests/{i}")


PAGE = """<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Sur quoi joue-t-on ?</title>
<style>
body{margin:0;font-family:Inter,"Segoe UI",system-ui,sans-serif;background:#f4f6fa;color:#142033}
header{background:#0f1b33;color:#fff;padding:16px 28px;font-size:18px;font-weight:650}
header span{color:#9fb0c8;font-weight:400;font-size:13px;margin-left:12px}
main{max-width:1200px;margin:0 auto;padding:24px 28px}
.banner{padding:12px 16px;border-radius:12px;margin-bottom:18px;font-weight:600}
.on{background:#e6f6ef;color:#0f8a5f}.off{background:#fff4e0;color:#9a5b00}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.card{background:#fff;border:2px solid #e3e8ef;border-radius:16px;padding:20px}
.card h2{margin:0 0 14px;font-size:18px}
.mode{font-size:22px;font-weight:800;padding:14px;border-radius:12px;text-align:center;margin-bottom:14px}
.real{background:#e6f6ef;color:#0f8a5f}.sim{background:#efe9fd;color:#6d3fd6}.down{background:#fdecea;color:#c2362f}
.card.realc{border-color:#bfe7d5}.card.simc{border-color:#cdbaf6}.card.downc{border-color:#f3c4c0}
.kv{display:grid;grid-template-columns:auto 1fr;gap:6px 14px;font-size:14px}.kv span:nth-child(odd){color:#5b6b82}
.ok{color:#0f8a5f;font-weight:650}.ko{color:#c2362f;font-weight:650}
.foot{color:#5b6b82;font-size:12.5px;margin-top:18px}
</style></head><body>
<header>Sur quoi joue-t-on ?<span>partenaire réel ou WireMock, mis à jour toutes les 3 secondes</span></header>
<main><div id="b" class="banner"></div><div class="grid" id="g"></div>
<div class="foot">Priorités WireMock : scénarios (1) &gt; relais si le partenaire répond (2) &gt; 401 sans token (4) &gt; réponses enregistrées (5) &gt; token fictif (6) &gt; relais si indisponible (10). Les 5xx ne sont jamais enregistrés.</div></main>
<script>
const L={cbs:"CBS / Amplitude",gimac:"GIMAC",maviance:"Maviance"};
async function r(){try{const d=await (await fetch("api/state")).json();
document.getElementById("b").className="banner "+(d.paused?"off":"on");
document.getElementById("b").textContent=d.paused?"Capture automatique en pause : la bascule est suspendue (./sara-demo.sh auto on)":"Capture automatique active : enregistrement et bascule toutes les "+d.interval+" s";
document.getElementById("g").innerHTML=Object.entries(d.partners).map(([k,p])=>{
let m,c,t; if(!p.wm_up){m="down";c="downc";t="WireMock arrêté : aucun appel possible";}
else if(p.scenarios.length){m="sim";c="simc";t="Scénario actif : "+p.scenarios.join(", ");}
else if(p.partner_up){m="real";c="realc";t="On joue sur le partenaire réel";}
else{m="sim";c="simc";t="On joue sur WireMock (rejeu)";}
return `<div class="card ${c}"><h2>${L[k]||k}</h2><div class="mode ${m}">${t}</div><div class="kv">
<span>Partenaire</span><span class="${p.partner_up?"ok":"ko"}">${p.partner_up?"disponible":"indisponible"}</span>
<span>WireMock</span><span class="${p.wm_up?"ok":"ko"}">${p.wm_up?"actif":"arrêté"}</span>
<span>Réponses enregistrées</span><span>${p.recorded}</span>
<span>Dernière capture</span><span>${p.last}</span>
<span>Vérifié à</span><span>${p.checked}</span></div></div>`}).join("");}catch(e){}}
r();setInterval(r,3000);
</script></body></html>"""


class UI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/api/state"):
            body = json.dumps({"paused": PAUSED["v"], "interval": INTERVAL, "partners": STATE}).encode()
            ctype = "application/json"
        else:
            body, ctype = PAGE.encode(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    port = int(os.environ.get("UI_PORT", "8090"))
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", port), UI).serve_forever, daemon=True).start()
    print(f"Interface : http://0.0.0.0:{port}", flush=True)
    partners = [Partner(p) for p in PARTNERS]
    print(f"Capture automatique : {', '.join(PARTNERS)}, toutes les {INTERVAL} s (5xx ignorés)", flush=True)
    while True:
        PAUSED["v"] = Path(os.environ.get("WIREMOCK_DIR", "/wiremock"), "PAUSE").exists()
        if PAUSED["v"]:
            time.sleep(INTERVAL)
            continue
        for p in partners:
            try:
                p.switch()
                p.capture()
            except Exception as e:
                p.log(f"en attente ({e})")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
