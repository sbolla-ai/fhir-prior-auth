"""Run the payer over HTTP (stdlib only) and call it from the provider side.

    python -m epa.http --port 8090          # payer endpoints
    epa run e1 --payer-url http://127.0.0.1:8090
"""
from __future__ import annotations

import argparse
import json
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .payer import Payer, PayerError

ROUTES = {"/cds-services/coverage-requirements": "order_sign", "/Questionnaire/$questionnaire-package": "questionnaire_package",
          "/Claim/$submit": "claim_submit"}


def make_handler(payer: Payer):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: dict):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/fhir+json" if "resourceType" in body else "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/cds-services":
                return self._send(200, payer.discovery())
            self._send(404, {"resourceType": "OperationOutcome", "issue": [{"severity": "error", "code": "not-found"}]})

        def do_POST(self):
            method = ROUTES.get(self.path)
            if method is None:
                return self._send(404, {"resourceType": "OperationOutcome", "issue": [{"severity": "error", "code": "not-found"}]})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                self._send(200, getattr(payer, method)(body))
            except (PayerError, json.JSONDecodeError, KeyError) as e:
                self._send(422, {"resourceType": "OperationOutcome", "issue": [{"severity": "error", "code": "processing", "diagnostics": str(e)}]})

    return Handler


class PayerClient:
    """Same interface as Payer, over HTTP."""

    def __init__(self, base: str, timeout: float = 15):
        self.base, self.timeout = base.rstrip("/"), timeout

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/fhir+json", "Accept": "application/fhir+json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise PayerError(json.loads(e.read()).get("issue", [{}])[0].get("diagnostics", str(e))) from e

    def order_sign(self, hook: dict) -> dict:
        return self._post("/cds-services/coverage-requirements", hook)

    def questionnaire_package(self, params: dict) -> dict:
        return self._post("/Questionnaire/$questionnaire-package", params)

    def claim_submit(self, bundle: dict) -> dict:
        return self._post("/Claim/$submit", bundle)


def serve(port: int = 8090, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(Payer()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8090)
    args = ap.parse_args()
    print(f"Demo payer listening on http://127.0.0.1:{args.port}")
    serve(args.port).serve_forever()
