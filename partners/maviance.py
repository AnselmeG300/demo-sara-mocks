"""Faux Maviance (Smobilpay S3P v2) : ping, devis, paiement, vérification.

Les chemins reprennent ceux de l'API S3P v2 (à vérifier contre la documentation Maviance).
Les réponses sont fictives et simplifiées ; la signature HMAC de l'API réelle n'est pas simulée.
"""
import hashlib
import time

from common import Base, serve

BASE = "/s3p/v2"
QUOTES = {}
PAYMENTS = {}


class Maviance(Base):
    NAME = "maviance"
    ROUTES = [
        ("GET", BASE + "/ping", "ping"),
        ("POST", BASE + "/quotestd", "quote"),
        ("POST", BASE + "/collectstd", "collect"),
        ("GET", BASE + "/verifytx", "verify"),
    ]

    def ping(self, _):
        self.send_json(200, {"time": time.strftime("%Y-%m-%dT%H:%M:%S+01:00"), "version": "3.0.0", "key": "DEMO"})

    def quote(self, _):
        b = self.body()
        amount = float(b.get("amount", 0))
        qid = "Q" + hashlib.sha1(f"{b.get('payItemId')}|{amount}".encode()).hexdigest()[:12]
        QUOTES[qid] = amount
        self.send_json(200, {"quoteId": qid, "payItemId": b.get("payItemId"), "amountLocalCur": amount,
                             "priceLocalCur": amount + 100, "priceSystemCur": amount + 100,
                             "localCur": "XAF", "systemCur": "XAF", "expiresAt": "dans 5 minutes"})

    def collect(self, _):
        b = self.body()
        qid = b.get("quoteId")
        if qid not in QUOTES:
            return self.send_json(404, {"respCode": 40401, "devMsg": "quoteId inconnu"})
        ptn = "PTN" + hashlib.sha1(f"{qid}|{b.get('trid')}".encode()).hexdigest()[:14].upper()
        PAYMENTS[ptn] = b
        self.send_json(200, {"ptn": ptn, "trid": b.get("trid"), "status": "SUCCESS",
                             "priceLocalCur": QUOTES[qid] + 100, "receiptNumber": "R" + ptn[-8:],
                             "serviceNumber": b.get("serviceNumber")})

    def verify(self, _):
        ptn = self.query().get("ptn", "")
        if ptn not in PAYMENTS:
            return self.send_json(200, [])
        self.send_json(200, [{"ptn": ptn, "status": "SUCCESS"}])


if __name__ == "__main__":
    serve(Maviance)
