"""Local OBS browser-source overlay for Rooki's live status, dialogue and mood."""
from __future__ import annotations
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from typing import Any


OVERLAY_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rooki Stream Overlay</title>
<style>
:root{color-scheme:dark;font-family:Inter,Segoe UI,Arial,sans-serif}
*{box-sizing:border-box}body{margin:0;background:transparent;color:#fff}
.panel{width:min(620px,96vw);padding:18px 22px;border:1px solid #b58aff88;
border-radius:18px;background:linear-gradient(135deg,#171126ed,#24143bee);
box-shadow:0 8px 32px #0008;backdrop-filter:blur(8px)}
.top{display:flex;align-items:center;gap:12px}
.avatar{width:38px;height:38px;display:grid;place-items:center;border-radius:50%;
background:#ffffff18;font-size:25px;animation:bob 2s ease-in-out infinite}
.avatar.excited,.avatar.victory{animation:pop .48s ease-in-out infinite alternate}
.avatar.dramatic{animation:shake .18s linear infinite}
.avatar.heartbreak,.avatar.shy{animation:sad 1.2s ease-in-out infinite}
.name{font-size:19px;font-weight:800;letter-spacing:.04em}
.status{margin-left:auto;padding:5px 10px;border-radius:999px;background:#ffffff18;
font-size:12px;text-transform:uppercase;letter-spacing:.08em}
.message{margin-top:12px;font-size:22px;line-height:1.35;font-weight:600;overflow-wrap:anywhere}
.footer{margin-top:9px;color:#c9bddc;font-size:11px}
@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-3px)}}
@keyframes pop{from{transform:scale(1) rotate(-5deg)}to{transform:scale(1.16) rotate(5deg)}}
@keyframes shake{0%,100%{transform:translateX(0)}25%{transform:translateX(-3px)}75%{transform:translateX(3px)}}
@keyframes sad{0%,100%{transform:translateY(0)}50%{transform:translateY(3px)}}
@media(prefers-reduced-motion:reduce){.avatar{animation:none!important}}
</style></head>
<body><section class="panel" aria-live="polite">
<div class="top"><span class="avatar" id="avatar" aria-label="Rooki mood">🌸</span>
<span class="name">ROOKI.exe</span><span class="status" id="status">Starting</span></div>
<div class="message" id="message">Every move is a lesson. Every loss is a level up.</div>
<div class="footer">Beginner chess streamer · learning one move at a time</div>
</section><script>
const faces={happy:"🌸",excited:"✨",curious:"👀",dramatic:"⚡",smug:"😏",victory:"👑",heartbreak:"🥺",shy:"🌷"};
async function refresh(){
 try{
  const response=await fetch('/state',{cache:'no-store'});
  if(!response.ok)return;
  const state=await response.json();
  document.getElementById('status').textContent=state.status||'Ready';
  document.getElementById('message').textContent=state.message||'Every move is a lesson.';
  const avatar=document.getElementById('avatar');
  const mood=faces[state.mood]?state.mood:'happy';
  avatar.textContent=faces[mood];avatar.className='avatar '+mood;
 }catch(_error){}
}
refresh();setInterval(refresh,350);
</script></body></html>
"""


class OverlayState:
    """Thread-safe state shared by the Rooki process and local OBS browser source."""
    VALID_MOODS = {"happy", "excited", "curious", "dramatic", "smug",
                   "victory", "heartbreak", "shy"}

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            "name": "ROOKI.exe", "status": "Starting",
            "message": "Every move is a lesson. Every loss is a level up.",
            "mood": "happy", "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def update(self, *, status: str | None = None, message: str | None = None,
               mood: str | None = None) -> None:
        with self._lock:
            if status is not None:
                self._state["status"] = str(status)[:40]
            if message is not None:
                self._state["message"] = str(message)[:300]
            if mood is not None:
                self._state["mood"] = mood if mood in self.VALID_MOODS else "happy"
            self._state["updated_at"] = datetime.now(timezone.utc).isoformat()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)


def create_overlay_server(state: OverlayState, *, port: int = 8765) -> ThreadingHTTPServer:
    """Bind only to loopback; the overlay is not exposed to the public network."""
    if not 0 <= int(port) <= 65535:
        raise ValueError("Overlay port must be between 0 and 65535 (0 selects an ephemeral port).")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/state":
                body = json.dumps(state.snapshot(), ensure_ascii=False).encode("utf-8")
                content_type = "application/json; charset=utf-8"
            elif self.path in {"/", "/overlay"}:
                body = OVERLAY_HTML.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", int(port)), Handler)
    server.daemon_threads = True
    return server
