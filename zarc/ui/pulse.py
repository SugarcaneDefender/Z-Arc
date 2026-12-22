"""A pulse wave of her voice, in your browser: http://127.0.0.1:8079/pulse (display.pulse_port; her
interface takes the address itself, and shows this page inside it).

Thin glowing lines (purple blending to red) that ring out like a struck wire when she speaks, follow her loudness 20 times a
second, and settle to a faint breathing line when she's quiet. Click the page for full screen.

Served only to this computer (127.0.0.1), with Python's own http.server: nothing to install,
nothing reachable from the network. Her loudness comes from the voice worker; the page gets it as
a small stream of numbers (server-sent events), never any audio.
"""

import json
import socket
from urllib.parse import parse_qs, urlparse
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__NAME__ - pulse</title>
<style>
  html, body { margin: 0; height: 100%; background: #02080c; overflow: hidden; cursor: none; }
  canvas { display: block; width: 100vw; height: 100vh; }
  #state { position: fixed; left: 0; right: 0; bottom: 4vh; text-align: center; font: 12px/1 "Segoe UI", sans-serif;
           letter-spacing: .4em; text-transform: uppercase; color: #cfefff; opacity: 0; transition: opacity .8s;
           text-shadow: 0 0 8px currentColor; }
</style></head>
<body><canvas id="c"></canvas><div id="state"></div>
<script>
// Her pulse: five damped waves like a plucked string, in one of a few colour sets, in one of two looks:
//   aero     dark glass: an aurora glow, the waves reflected on a glossy floor, bubbles rising off them
//   classic  the original: black, with tiny square sparks
// Both follow display.pulse_palette / display.pulse_look live (Settings), sent along with her voice level.
const PALETTES = {
  aqua:    ["#4fe0ff", "#2d8cff"],
  lime:    ["#b4ff5a", "#2fd16a"],
  aurora:  ["#46f5c8", "#47a8ff", "#a774ff"],
  ocean:   ["#2ee8d8", "#1a6fd6"],
  sunset:  ["#ffc057", "#ff5f86"],
  sakura:  ["#ffb3e1", "#c07bff"],
  ember:   ["#ffd24a", "#ff6a2a"],
  classic: ["#9d3cff", "#ff2a6a"],
  custom:  "__COLOR__".split(",").map(s => s.trim()).filter(s => /^#[0-9a-f]{6}$/i.test(s)),
};
let palette = "__PALETTE__", look = "__LOOK__";
const cols = () => { const p = PALETTES[palette]; return p && p.length ? p : PALETTES.aqua; };
const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
function along(t) {                                    // a colour along the set, t in 0..1
  const c = cols(); if (c.length === 1) return hex(c[0]);
  const x = t * (c.length - 1), i = Math.min(c.length - 2, Math.floor(x)), f = x - i, a = hex(c[i]), b = hex(c[i + 1]);
  return a.map((v, k) => Math.round(v + (b[k] - v) * f));
}
const rgb = (c, a = 1) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;
const traceColor = i => rgb(along(i / 4));
const cv = document.getElementById("c"), ctx = cv.getContext("2d"), label = document.getElementById("state");
let W = 0, H = 0, dpr = 1;
function resize() {
  dpr = window.devicePixelRatio || 1; W = innerWidth; H = innerHeight;
  cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}
addEventListener("resize", resize); resize();
const EMBED = location.search.includes("embed");                 // inside her interface (/face)
if (EMBED) document.body.style.cursor = "auto";
else addEventListener("click", () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen());

let level = 0, state = "idle", amp = 0, ring = 0, last = performance.now(), parts = [], spawn = 0;
function connect() {
  const es = new EventSource("/events");
  es.onmessage = e => { const d = JSON.parse(e.data); level = d.v; state = d.s;
                        if (d.p && d.p !== palette) palette = d.p; if (d.k && d.k !== look) look = d.k; };
  es.onerror = () => { es.close(); state = "offline"; setTimeout(connect, 2000); };
}
connect();

const traces = [0, 1, 2, 3, 4].map(i => ({ f: 2.6 + i * 0.37, sp: 1.3 + i * 0.41, ph: i * 1.7, a: 1 - i * 0.13 }));

function background(aero, now) {
  ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1;
  if (!aero) {
    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, "#000"); g.addColorStop(0.6, "#030104"); g.addColorStop(1, "#12061a");
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); return;
  }
  const g = ctx.createLinearGradient(0, 0, 0, H);                 // deep water to near black
  g.addColorStop(0, "#04131c"); g.addColorStop(0.55, "#03101a"); g.addColorStop(1, "#010508");
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  const c0 = along(0), c1 = along(1), sway = Math.sin(now / 5200) * W * 0.08;
  for (const [x, y, r, c, a] of [[W * 0.3 + sway, H * 0.25, W * 0.55, c0, 0.13], [W * 0.75 - sway, H * 0.35, W * 0.5, c1, 0.10]]) {
    const rg = ctx.createRadialGradient(x, y, 0, x, y, r);         // the aurora: two soft glows, slowly drifting
    rg.addColorStop(0, rgb(c, a)); rg.addColorStop(1, rgb(c, 0));
    ctx.fillStyle = rg; ctx.fillRect(0, 0, W, H);
  }
}

function floor(fy) {                                              // the glossy floor the waves stand on
  const g = ctx.createLinearGradient(0, fy, 0, H);
  g.addColorStop(0, "rgba(120,200,230,.10)"); g.addColorStop(0.04, "rgba(20,60,80,.35)"); g.addColorStop(1, "rgba(0,0,0,.6)");
  ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1; ctx.fillStyle = g; ctx.fillRect(0, fy, W, H - fy);
  const l = ctx.createLinearGradient(0, 0, W, 0);
  l.addColorStop(0, "rgba(255,255,255,0)"); l.addColorStop(0.5, "rgba(220,245,255,.45)"); l.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = l; ctx.fillRect(0, fy, W, 1);
}

function gloss() {                                                // glass: a soft sheen over the top
  const g = ctx.createLinearGradient(0, 0, 0, H * 0.42);
  g.addColorStop(0, "rgba(255,255,255,.07)"); g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.globalCompositeOperation = "source-over"; ctx.globalAlpha = 1; ctx.fillStyle = g; ctx.fillRect(0, 0, W, H * 0.42);
}

function frame(now) {
  const dt = Math.min(0.05, (now - last) / 1000); last = now;
  const aero = look !== "classic";
  const target = Math.min(1, Math.sqrt(level) * 2.6);           // speech is quiet in raw numbers: lift it
  amp += (target - amp) * (target > amp ? 0.45 : 0.08);          // quick to rise, slow to settle
  ring += dt * (1.2 + amp * 5);
  background(aero, now);

  const cy = aero ? H * 0.44 : H / 2, fy = H * 0.67, x0 = W * 0.02, span = W * 0.98;
  const breathe = 0.5 + 0.5 * Math.sin(now / 1400);
  let base;                                                      // how tall the wave is, in pixels
  if (state === "speaking") base = 8 + amp * H * (aero ? 0.24 : 0.3);
  else if (state === "listening") base = 5 + breathe * 10;
  else if (state === "resting") base = 1 + breathe * 1.5;
  else base = 2 + breathe * 3;
  const alpha = state === "resting" ? 0.25 : state === "offline" ? 0.12 : 0.85;
  const waveY = (t, u) => cy - base * t.a * Math.exp(-2.6 * u) * (1 - Math.exp(-u * 45))
                               * Math.sin(2 * Math.PI * t.f * u * 1.6 - ring * t.sp - t.ph);
  const draw = (mirror, a, blur) => {
    ctx.globalCompositeOperation = "lighter"; ctx.lineWidth = aero ? 2 : 1.6;
    traces.forEach((t, i) => {
      const col = traceColor(i);
      ctx.shadowColor = col; ctx.shadowBlur = blur;
      ctx.beginPath();
      for (let k = 0; k <= 480; k++) {
        const u = k / 480, x = x0 + u * span;
        let y = waveY(t, u);
        if (mirror) y = fy + (fy - y) * 0.42;      // mirrored under the floor line, squashed
        k ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      ctx.strokeStyle = col; ctx.globalAlpha = a * (0.35 + 0.65 * t.a);
      ctx.stroke();
    });
    ctx.shadowBlur = 0;
  };
  if (aero) floor(fy);
  draw(false, alpha, 10 + amp * 22);
  if (aero) draw(true, alpha * 0.18, 6);                         // its reflection on the floor

  // Off the wave: round glassy bubbles drifting up (aero), or tiny square sparks (classic). The bubbles are
  // few, small and faint, and quick and restless: each has its own wobble (speed, width) and gets nudged
  // off course now and then, so they scatter rather than rise in a column.
  const rate = state === "speaking" ? 30 + amp * 260 : state === "listening" ? 6 : state === "resting" ? 0.6 : 2;
  spawn += rate * dt * (aero ? 0.28 : 1);
  while (spawn >= 1 && parts.length < 420) {
    spawn -= 1;
    const u = Math.pow(Math.random(), 1.8);
    const ti = Math.floor(Math.random() * traces.length);
    const speed = 12 + Math.random() * 30 + amp * 70, ang = Math.random() * Math.PI * 2;
    parts.push({ x: x0 + u * span, y: waveY(traces[ti], u), vx: Math.cos(ang) * speed * (aero ? 0.7 : 0.6),
                 vy: aero ? -(28 + Math.random() * 50 + amp * 80) : Math.sin(ang) * speed - 10, life: 0,
                 max: (aero ? 0.9 : 0.8) + Math.random() * (aero ? 1.1 : 1.8),
                 size: aero ? 1.5 + Math.random() * 3 : (Math.random() < 0.8 ? 1.5 : 2.5),
                 col: along(ti / 4), wob: Math.random() * 6, wf: 4 + Math.random() * 9, wa: 10 + Math.random() * 26 });
  }
  if (spawn > 1) spawn = 1;
  parts = parts.filter(p => (p.life += dt) < p.max);
  ctx.globalCompositeOperation = aero ? "source-over" : "lighter";
  for (const p of parts) {
    if (aero && Math.random() < dt * 2.5) p.vx += (Math.random() - 0.5) * 90;      // a nudge off course
    p.x += (p.vx + (aero ? Math.sin(p.life * p.wf + p.wob) * p.wa : 0)) * dt; p.y += p.vy * dt;
    p.vx *= 0.985; p.vy = aero ? p.vy * 0.995 : p.vy * 0.985 - 4 * dt;
    const fade = alpha * Math.pow(1 - p.life / p.max, 1.5);
    if (!aero) { ctx.globalAlpha = fade; ctx.fillStyle = rgb(p.col); ctx.fillRect(p.x, p.y, p.size, p.size); continue; }
    ctx.globalAlpha = fade * 0.62;
    const r = p.size, g = ctx.createRadialGradient(p.x - r * 0.35, p.y - r * 0.35, r * 0.1, p.x, p.y, r);
    g.addColorStop(0, "rgba(255,255,255,.85)"); g.addColorStop(0.35, rgb(p.col, 0.25)); g.addColorStop(0.85, rgb(p.col, 0.35));
    g.addColorStop(1, rgb(p.col, 0.8));
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.fill();
  }
  ctx.globalAlpha = 1;
  if (aero) gloss();
  label.textContent = state === "speaking" || state === "idle" ? "" : state;
  label.style.color = rgb(along(0));
  label.style.opacity = label.textContent ? 0.45 : 0;
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
</script></body></html>
"""


def in_use(port: int) -> bool:
    """Something is already answering on this port (another web page, a llama.cpp server...)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


class Pulse:
    def __init__(self, cfg: dict, name: str, state_fn, face=None):
        dc = cfg.get("display") or {}
        self.port = int(dc.get("pulse_port", 8079))
        self.avoid = {int((cfg.get("server") or {}).get("port", 8077))}     # llama-server's own port
        self.dc = dc
        self.page = (PAGE.replace("__NAME__", name).replace("__COLOR__", str(dc.get("pulse_color", "#9d3cff, #ff2a6a")))
                     .replace("__PALETTE__", str(dc.get("pulse_palette", "aqua")))
                     .replace("__LOOK__", str(dc.get("pulse_look", "aero"))).encode("utf-8"))
        self.state_fn = state_fn         # -> {"v": loudness 0..1, "s": speaking|listening|resting|idle}
        self.server = None
        self.problem = ""
        self.face = face                 # her interface (zarc/ui/face.py), served alongside at /face

    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def face_url(self) -> str:
        return self.url() + "/"

    def pulse_url(self) -> str:
        return self.url() + ("/pulse" if self.face else "")

    def start(self) -> bool:
        pulse = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass                                     # quiet: nothing printed into her chat

            def local(self) -> bool:
                """Only pages from this computer, addressed as this computer: a site elsewhere that points
                its own name at 127.0.0.1 still says its own name here, and is turned away."""
                host = (self.headers.get("Host") or "").split(":")[0].strip("[]").lower()
                return host in ("127.0.0.1", "localhost", "::1")

            def reply(self, code: int, body: bytes, kind: str = "application/json") -> None:
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def mjpeg(self, face):
                """The live camera preview: a motion-JPEG stream (an <img> plays it), each new frame the
                camera gives, up to 30 a second, while the page shows it. Nothing is saved; private mode
                sends nothing."""
                import time as _t
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                cam = face.me.camera
                last, blank_since = -1, _t.monotonic()
                try:
                    while True:
                        if cam.page_live():
                            return                                # her interface shows its own live video
                        if cam.frames == last and cam.is_open():
                            _t.sleep(0.01)                        # wait for the camera's next frame
                            continue
                        last = cam.frames
                        jpeg = cam.preview()
                        if jpeg is None:
                            if cam.mode() == "private" or _t.monotonic() - blank_since > 60:
                                return                            # (the page says there's no picture)
                            _t.sleep(0.2)
                            continue
                        blank_since = _t.monotonic()
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                        self.wfile.flush()
                        _t.sleep(1 / 30)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            def do_POST(self):
                face = pulse.face
                if not face or not self.local() or self.headers.get("X-Zarc-Token") != face.token:
                    return self.reply(403, b'{"error": "not allowed"}')
                try:
                    limit = {"/api/background": 36, "/api/motions": 42}.get(urlparse(self.path).path, 4)   # MB: a picture, a motion, or a big lorebook
                    size = min(int(self.headers.get("Content-Length") or 0), limit * 1024 * 1024)
                    data = json.loads(self.rfile.read(size) or b"{}")
                except (ValueError, OSError):
                    return self.reply(400, b'{"error": "bad request"}')
                path = urlparse(self.path).path
                if path == "/api/say":
                    problem = face.say(str(data.get("text", "")))
                elif path == "/api/lore":
                    problem = face.save_lore(data.get("entries"))
                elif path == "/api/persona":
                    problem = face.save_persona_card(data.get("text"), data.get("stamp"))
                elif path == "/api/settings":
                    problem = face.set_setting(str(data.get("key", "")), data.get("value"))
                elif path == "/api/background":
                    problem = face.background_action(data)
                elif path == "/api/motions":
                    problem = face.motions_action(data)
                elif path == "/api/faces":
                    problem = face.faces_action(data)
                elif path == "/api/camera":
                    problem = face.camera_action(str(data.get("action", "")), data)
                elif path == "/api/note":
                    problem = face.note(str(data.get("text", "")))
                elif path == "/api/bye":
                    problem = face.bye(str(data.get("id", ""))[:40])
                elif path == "/api/action":
                    problem = face.action(str(data.get("action", "")))
                else:
                    return self.reply(404, b'{"error": "no such thing"}')
                said = getattr(face, "said", "") if face else ""
                if face:
                    face.said = ""
                self.reply(200, json.dumps({"ok": not problem, "problem": problem, "said": said}).encode())

            def do_GET(self):
                if not self.local():
                    return self.reply(403, b"not allowed", "text/plain")
                url = urlparse(self.path)
                face = pulse.face
                if face and url.path == "/":
                    return self.reply(200, face.page(), "text/html; charset=utf-8")
                if face and url.path == "/api/history":
                    q = parse_qs(url.query)
                    before = int(q["before"][0]) if q.get("before", [""])[0].isdigit() else None
                    n = int(q["n"][0]) if q.get("n", [""])[0].isdigit() else 80
                    return self.reply(200, json.dumps(face.history(before, n)).encode())
                if face and url.path.startswith("/static/"):
                    data, kind = face.static(url.path[len("/static/"):])
                    return self.reply(200, data, kind) if data is not None else self.reply(404, b"no", "text/plain")
                if face and url.path == "/body/info":
                    return self.reply(200, json.dumps({"url": face.body_url()}).encode("utf-8"))
                if face and url.path == "/body/model.vrm":
                    model = face.body_model()
                    if not model:
                        return self.reply(404, b"no body", "text/plain")
                    return self.reply(200, model.read_bytes(), "model/gltf-binary")
                if face and url.path in ("/api/backgrounds", "/camera.mjpg", "/api/outfits", "/body/thumb", "/api/motions",
                                         "/motions/file", "/motions/thumb") or (face and url.path.startswith("/bg/")):
                    q = parse_qs(url.query)
                    if q.get("k", [""])[0] != face.token:
                        return self.reply(403, b'{"error": "not allowed"}')
                    if url.path == "/api/motions":
                        return self.reply(200, json.dumps(face.motions_data(), ensure_ascii=False).encode("utf-8"))
                    if url.path == "/motions/file" or url.path == "/motions/thumb":
                        p = face.motion_file(q.get("f", [""])[0], thumb=url.path.endswith("thumb"))
                        if not p:
                            return self.reply(404, b"no such motion", "text/plain")
                        return self.reply(200, p.read_bytes(), "image/jpeg" if url.path.endswith("thumb") else
                                          "application/octet-stream" if p.suffix.lower() == ".vmd" else "model/gltf-binary")
                    if url.path == "/api/outfits":
                        return self.reply(200, json.dumps(face.outfits(), ensure_ascii=False).encode("utf-8"))
                    if url.path == "/body/thumb":
                        data, kind = face.outfit_thumb(q.get("m", [""])[0])
                        return self.reply(200, data, kind) if data else self.reply(404, b"no picture", "text/plain")
                    if url.path == "/api/backgrounds":
                        return self.reply(200, json.dumps(face.backgrounds(), ensure_ascii=False).encode("utf-8"))
                    if url.path.startswith("/bg/"):
                        from urllib.parse import unquote
                        data, kind = face.background_file(unquote(url.path[4:]))
                        return self.reply(200, data, kind) if data is not None else self.reply(404, b"no", "text/plain")
                    return self.mjpeg(face)
                if face and url.path in ("/api/info", "/api/media", "/api/episodes", "/api/lore", "/api/settings",
                                         "/api/faces", "/api/persona"):
                    # Her recent audio and pictures: only for the page that holds the key.
                    q = parse_qs(url.query)
                    if q.get("k", [""])[0] != face.token:
                        return self.reply(403, b'{"error": "not allowed"}')
                    if url.path == "/api/info":
                        return self.reply(200, json.dumps(face.info()).encode())
                    if url.path in ("/api/episodes", "/api/lore", "/api/settings", "/api/faces", "/api/persona"):
                        fn = {"/api/episodes": face.episodes, "/api/lore": face.lore, "/api/settings": face.settings,
                              "/api/faces": face.faces_data, "/api/persona": face.persona_card}[url.path]
                        return self.reply(200, json.dumps(fn(), ensure_ascii=False).encode("utf-8"))
                    try:
                        data, kind = face.media(int(q.get("n", ["0"])[0]), int(q.get("i", ["0"])[0]))
                    except ValueError:
                        data, kind = None, None
                    if data is None:
                        return self.reply(404, b"gone", "text/plain")
                    return self.reply(200, data, kind)
                if face and url.path == "/stream":
                    from .face import sse
                    page = (parse_qs(url.query).get("p") or [""])[0][:40]
                    return sse(self, face.subscribe(), face, page)
                if self.path.startswith("/events"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    try:
                        while True:
                            d = dict(pulse.state_fn(), p=str(pulse.dc.get("pulse_palette", "aqua")),
                                     k=str(pulse.dc.get("pulse_look", "aero")))     # her colours, live from Settings
                            self.wfile.write(("data: " + json.dumps(d) + "\n\n").encode())
                            self.wfile.flush()
                            time.sleep(1 / 30)
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        return
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(pulse.page)))
                self.end_headers()
                self.wfile.write(pulse.page)

        class Server(ThreadingHTTPServer):
            # Never share a port: on Windows, "reuse address" lets a second program bind a port that's
            # already taken, and the browser then reaches the other one (a llama.cpp page, say).
            allow_reuse_address = False

            def handle_error(self, request, client_address):
                # A window closing mid-request drops its connection; that's normal, not worth a traceback.
                import sys
                if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
                    return
                super().handle_error(request, client_address)

            def server_bind(self):
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                super().server_bind()

        tried = []
        for port in range(self.port, self.port + 20):
            if port in self.avoid or in_use(port):
                tried.append(port)
                continue
            try:
                self.server = Server(("127.0.0.1", port), Handler)
                self.port = port
                break
            except OSError:
                tried.append(port)
        if not self.server:
            self.problem = f"no free port from {self.port} to {self.port + 19}; change display.pulse_port"
            return False
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return True

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
