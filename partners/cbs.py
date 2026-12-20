"""Faux CBS (Amplitude) : jeton OAuth et consultation d'un client. Données fictives."""
from common import Base, new_token, serve

CUSTOMERS = {
    "193": {"customerId": "193", "name": "Awa Demo", "phone": "+237 6 00 00 01 93", "agency": "00001 Douala Akwa",
            "accounts": [{"number": "10005 00001 00000193 01", "currency": "XAF", "balance": 150000.00}]},
    "204": {"customerId": "204", "name": "Paul Demo", "phone": "+237 6 00 00 02 04", "agency": "00002 Yaoundé Centre",
            "accounts": [{"number": "10005 00002 00000204 01", "currency": "XAF", "balance": 42500.50},
                         {"number": "10005 00002 00000204 02", "currency": "XAF", "balance": 1200000.00}]},
    "311": {"customerId": "311", "name": "Mireille Demo", "phone": "+237 6 00 00 03 11", "agency": "00001 Douala Akwa",
            "accounts": [{"number": "10005 00001 00000311 01", "currency": "XAF", "balance": 0.00}]},
}


class CBS(Base):
    NAME = "cbs-amplitude"
    ROUTES = [
        ("POST", "/amplitude/oauth/token", "token"),
        ("GET", "/rest/customers/v1/", "customer"),
    ]

    def token(self, _):
        self.body()
        self.send_json(200, {"access_token": new_token(), "token_type": "Bearer", "expires_in": 3600})

    def customer(self, cid):
        if not self.bearer_ok():
            return self.send_json(401, {"error": "jeton absent ou invalide"})
        c = CUSTOMERS.get(cid)
        if not c:
            return self.send_json(404, {"error": "client inconnu", "customerId": cid})
        self.send_json(200, c)


if __name__ == "__main__":
    serve(CBS)
