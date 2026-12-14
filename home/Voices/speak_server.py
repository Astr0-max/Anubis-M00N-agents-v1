import json
import re
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
import speak

speak.get_engine()
spoken_ids = set()
NO_WIN = 0x08000000

def trigger_speech(persona: str, text: str):
    p = (persona or "anubis").lower()
    if p == "m00n":
        p = "moon"
    if p not in speak.PERSONAS:
        p = "anubis"
    cleaned = (text or "").strip()
    if cleaned:
        threading.Thread(target=speak.speak, args=(p, cleaned), daemon=True).start()

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        trigger_speech(data.get("persona", "anubis"), data.get("text", ""))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass

def find_opencode_ports():
    try:
        tasks = subprocess.check_output(["tasklist", "/FO", "CSV", "/NH"], text=True, creationflags=NO_WIN)
        pids = set()
        for line in tasks.splitlines():
            if "opencode" in line.lower():
                cols = [c.strip('"') for c in line.split('","')]
                if len(cols) >= 2 and cols[1].isdigit():
                    pids.add(cols[1])
        if not pids:
            return []
        net = subprocess.check_output(["netstat", "-ano", "-p", "TCP"], text=True, creationflags=NO_WIN)
        ports = []
        for line in net.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[3] == "LISTENING" and parts[4] in pids:
                m = re.search(r":(\d+)$", parts[1])
                if m:
                    ports.append(int(m.group(1)))
        return sorted(set(ports))
    except Exception:
        return []

def fetch_and_speak(port: int, sid: str):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/session/{sid}/message", timeout=5) as r:
            msgs = json.loads(r.read().decode("utf-8"))
        for m in reversed(msgs):
            info = m.get("info", m)
            if info.get("role") != "assistant":
                continue
            mid = info.get("id")
            if not mid or mid in spoken_ids:
                return
            parts = m.get("parts", [])
            text = "\n".join(p.get("text", "") for p in parts if p.get("type") == "text").strip()
            if text:
                spoken_ids.add(mid)
                trigger_speech(info.get("agent", "anubis"), text)
            return
    except Exception:
        pass

def watch_opencode_sse():
    while True:
        ports = find_opencode_ports() or [4096]
        for port in ports:
            url = f"http://127.0.0.1:{port}/event"
            try:
                req = urllib.request.Request(url, headers={"Accept": "text/event-stream"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    for raw_line in resp:
                        line = raw_line.decode("utf-8", errors="ignore").strip()
                        if not line.startswith("data:"):
                            continue
                        payload = json.loads(line[5:].strip())
                        ev = payload.get("payload", payload)
                        if ev.get("type") in ("session.idle", "session.status"):
                            props = ev.get("properties", {})
                            sid = props.get("sessionID") or props.get("id")
                            if sid:
                                fetch_and_speak(port, sid)
            except Exception:
                pass
        time.sleep(2)

threading.Thread(target=watch_opencode_sse, daemon=True).start()
HTTPServer(("127.0.0.1", 7891), Handler).serve_forever()
