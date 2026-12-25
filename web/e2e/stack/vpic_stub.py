"""A stand-in for NHTSA's VIN decoder, so browser tests don't depend on the live service."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer

KNOWN = {
    "1HGCM82633A004352": {
        "Make": "HONDA",
        "Model": "Accord",
        "ModelYear": "2003",
        "BodyClass": "Coupe",
        "VehicleType": "PASSENGER CAR",
        "Manufacturer": "AMERICAN HONDA MOTOR CO., INC.",
        "ErrorText": "0 - VIN decoded clean. Check Digit (9th position) is correct",
    }
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        vin = self.path.split("?")[0].rsplit("/", 1)[-1].upper()
        result = KNOWN.get(vin, {"ErrorText": "7 - Manufacturer is not registered"})
        body = json.dumps({"Results": [result]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
