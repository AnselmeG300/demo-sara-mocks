"""Faux GIMAC : jeton OAuth et virement interopérable.

Le chemin de base /stdendpointfacade/v1/external et /oauth/token sont ceux de l'API réelle.
Les routes /transfers et les réponses sont fictives (illustration pour la démo).
"""
import hashlib

from common import Base, new_token, serve

BASE = "/stdendpointfacade/v1/external"
TRANSFERS = {}


class GIMAC(Base):
    NAME = "gimac"
    ROUTES = [
        ("POST", BASE + "/oauth/token", "token"),
        ("POST", BASE + "/transfers", "transfer"),
        ("GET", BASE + "/transfers/", "transfer_status"),
    ]

    def token(self, _):
        self.body()
        self.send_json(200, {"access_token": new_token(), "token_type": "bearer", "expires_in": 300, "scope": "read write"})

    def transfer(self, _):
        if not self.bearer_ok():
            return self.send_json(401, {"error": "invalid_token"})
        b = self.body()
        ref = "GIM" + hashlib.sha1(repr(sorted(b.items())).encode()).hexdigest()[:10].upper()
        TRANSFERS[ref] = b
        self.send_json(201, {"reference": ref, "state": "ACCEPTED", "amount": b.get("amount"),
                             "currency": "XAF", "receiverInstitution": b.get("receiverInstitution"),
                             "receiverWallet": b.get("receiverWallet")})

    def transfer_status(self, ref):
        if not self.bearer_ok():
            return self.send_json(401, {"error": "invalid_token"})
        if ref not in TRANSFERS:
            return self.send_json(404, {"error": "référence inconnue"})
        self.send_json(200, {"reference": ref, "state": "SUCCESS"})


if __name__ == "__main__":
    serve(GIMAC)
