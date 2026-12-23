"""Talks to the local DreamStudio app over its tool interface."""
import base64
import json
import subprocess


class Studio:
    def __init__(self):
        self.p = subprocess.Popen(["/Applications/DreamStudio.app/Contents/MacOS/dreamstudio-desktop", "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.n = 0
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "local", "version": "1"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, d):
        self.p.stdin.write(json.dumps(d) + "\n")
        self.p.stdin.flush()

    def rpc(self, method, params):
        self.n += 1
        self._send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
        for line in self.p.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("id") == self.n:
                return d.get("result", d)

    def __call__(self, tool, save=None, **args):
        r, out = self.rpc("tools/call", {"name": tool, "arguments": args}), []
        for c in r.get("content", []):
            if c.get("type") == "image" and save:
                open(save, "wb").write(base64.b64decode(c["data"]))
            elif c.get("type") == "text":
                out.append(c["text"])
        t = "\n".join(out) or json.dumps(r)[:500]
        try:
            return json.loads(t)
        except ValueError:
            return t
