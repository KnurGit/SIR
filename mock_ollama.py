"""Atrapa serwera Ollama (tylko do testu kodu klienta bez GPU/modelu): odpowiada na /api/chat obiektem zgodnym z żądanym schematem `format`."""
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

def sample(s):
    t = s.get("type")
    if "enum" in s: return s["enum"][0] if s["enum"][0] is not None else s["enum"][-1]
    if t == "object" or "properties" in s: return {k: sample(v) for k, v in s.get("properties", {}).items()}
    if t == "array": return []
    if isinstance(t, list): return None
    if t == "string": return "x"
    if t == "number": return 0
    return None

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert req["stream"] is False and "format" in req and req["messages"][0]["role"] == "system"
        body = json.dumps({"message": {"role": "assistant", "content": json.dumps(sample(req["format"]))}}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass

if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 11434), H).serve_forever()
