"""LEGACY end-to-end check for the pre-2.3 DOM (home/controls/devices).

Kept for reference only: the selectors and fake route table predate the five-screen UI. The maintained browser
check is `tests/browser/smoke_ui.py`. Set PHONEDECK_RUN_LEGACY_UI=1 to run this file anyway.
"""
"""Real frontend  <->  real backend protocol code. Only the HTTP/WebSocket transport is a tiny stdlib stand-in."""
import asyncio, base64, hashlib, json, os, socket, stat, struct, sys, tempfile, threading
from pathlib import Path

if os.environ.get("PHONEDECK_RUN_LEGACY_UI") != "1":
    raise SystemExit("This suite targets the pre-2.3 DOM. Use tests/browser/smoke_ui.py "
                     "(or set PHONEDECK_RUN_LEGACY_UI=1 to run it anyway).")

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO)); sys.path.insert(0, str(REPO / "tests"))
import test_server_glue as G            # installs fastapi stand-ins when FastAPI is absent; gives us the fake player scripts
from playwright.sync_api import sync_playwright

tmp = Path(tempfile.mkdtemp()); (tmp / "bin").mkdir()
for name, text in G.SHIMS.items():
    (tmp / "bin" / name).write_text(text); (tmp / "bin" / name).chmod(0o755)
os.environ["PATH"] = f"{tmp/'bin'}:{os.environ['PATH']}"
from phonedeck import config as cfgmod
cfgmod.CONFIG_FILE, cfgmod.DEVICES_FILE = tmp / "config.json", tmp / "devices.json"
from phonedeck import server as srv        # the REAL route handlers, session, hub, registry, auth
from phonedeck.session import Disconnected, Session

WEB = REPO / "phonedeck" / "web"; GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}

class Req:
    def __init__(self, body, headers, host="127.0.0.1", path="/"):
        self.client, self._b, self.headers, self.url = G.Obj(host=host), body, headers, G.Obj(path=path)
    async def json(self):
        if self._b is None: raise ValueError("no body")
        return self._b

class WSock:
    peer = "127.0.0.1"
    def __init__(self, r, w): self.r, self.w, self.closed, self.lock = r, w, False, asyncio.Lock()
    async def _frame(self):
        b = await self.r.readexactly(2); op, ln, masked = b[0] & 15, b[1] & 127, b[1] & 128
        if ln == 126: ln = struct.unpack(">H", await self.r.readexactly(2))[0]
        elif ln == 127: ln = struct.unpack(">Q", await self.r.readexactly(8))[0]
        key = await self.r.readexactly(4) if masked else b"\0\0\0\0"
        data = bytearray(await self.r.readexactly(ln))
        for i in range(ln): data[i] ^= key[i % 4]
        return op, bytes(data)
    async def _send(self, op, data):
        n = len(data); head = bytes([0x80 | op]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n))
        async with self.lock: self.w.write(head + data); await self.w.drain()
    async def receive_text(self):
        while True:
            if self.closed: raise Disconnected()
            try: op, data = await self._frame()
            except (asyncio.IncompleteReadError, ConnectionError): raise Disconnected()
            if op == 1: return data.decode()
            if op == 8: self.closed = True; raise Disconnected()
            if op == 9: await self._send(10, data)
    async def send_json(self, d):
        if self.closed: raise Disconnected()
        try: await self._send(1, json.dumps(d).encode())
        except Exception: raise Disconnected()
    async def close(self, code=1000):
        if self.closed: return
        self.closed = True
        try: await self._send(8, struct.pack(">H", code)); self.w.close()
        except Exception: pass

ROUTES = [("GET","/api/health",lambda r,m: srv.health()), ("POST","/api/pair",lambda r,m: srv.pair(r)),
          ("GET","/api/devices",lambda r,m: srv.list_devices(r)), ("POST","/api/devices/pairing-code",lambda r,m: srv.phone_pairing_code(r)),
          ("PUT","/api/layout",lambda r,m: srv.put_layout(r)), ("DELETE","/api/devices/me",lambda r,m: srv.unpair_me(r))]

async def handle(r, w):
    head = (await r.readuntil(b"\r\n\r\n")).decode(); line, *hl = head.split("\r\n"); method, path, _ = line.split(" ", 2)
    headers = {k.lower(): v.strip() for k, v in (x.split(":", 1) for x in hl if ":" in x)}
    if headers.get("upgrade", "").lower() == "websocket" and path == "/ws":
        acc = base64.b64encode(hashlib.sha1((headers["sec-websocket-key"] + GUID).encode()).digest()).decode()
        w.write(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode()); await w.drain()
        await Session(WSock(r, w), srv.services).run(); return
    body = json.loads(await r.readexactly(int(headers["content-length"]))) if int(headers.get("content-length", 0)) else None
    status, payload, ctype = 200, b"", "application/json"
    try:
        path = path.split("?")[0]
        if path.startswith("/api/"):
            req, handler = Req(body, headers, path=path), None
            if method == "PATCH" and path.startswith("/api/devices/"): handler = lambda: srv.rename_device(path.rsplit("/", 1)[1], req)
            elif method == "DELETE" and path.startswith("/api/devices/") and path != "/api/devices/me": handler = lambda: srv.revoke_device(path.rsplit("/", 1)[1], req)
            else:
                for m_, p_, fn in ROUTES:
                    if m_ == method and p_ == path: handler = (lambda fn=fn: fn(req, method)); break
            out = await handler() if handler else None
            if out is None: status, out = 404, {"error": "no route"}
            if hasattr(out, "status_code"): status, out = out.status_code, json.loads(out.body)
            payload = json.dumps(out).encode()
        else:
            f = WEB / ("index.html" if path == "/" else path.lstrip("/")); payload, ctype = f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream")
    except srv.HTTPException as e: status, payload = e.status_code, json.dumps({"detail": e.detail}).encode()
    except FileNotFoundError: status, payload = 404, b"{}"
    w.write(f"HTTP/1.1 {status} X\r\nContent-Type: {ctype}\r\nContent-Length: {len(payload)}\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n".encode() + payload); await w.drain(); w.close()

loop = asyncio.new_event_loop()
def run_loop():
    asyncio.set_event_loop(loop); s = loop.run_until_complete(asyncio.start_server(handle, "127.0.0.1", 8795)); loop.run_forever()
threading.Thread(target=run_loop, daemon=True).start()
call = lambda coro: asyncio.run_coroutine_threadsafe(coro, loop).result(5)
LOCAL = {"x-phonedeck-cli": "1"}
URL = "http://127.0.0.1:8795/"
import time; time.sleep(0.5)

R, ERRS = {}, []
def check(n, c, d=""):
    R[n] = bool(c)
    if not c: print("   detail:", n, "->", d)

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
    pg = ctx.new_page(); pg.on("pageerror", lambda e: ERRS.append(str(e))); pg.on("console", lambda m: ERRS.append(m.text) if m.type == "error" and "favicon" not in m.text else None)
    pg.goto(URL); pg.wait_for_timeout(400)
    check("R1 unpaired phone is sent to the pairing screen", pg.is_visible("#pair"))
    pg.fill("#pair-code", "000000"); pg.click("#pair-go"); pg.wait_for_timeout(300)
    check("R2 wrong/absent code is refused with a message", "pairing code" in pg.inner_text("#pair-err").lower() or "No active" in pg.inner_text("#pair-err"), pg.inner_text("#pair-err"))
    code = call(srv.local_pairing_code(Req(None, LOCAL, path="/api/local/pairing-code")))["code"]      # what `phonedeck pair` does
    pg.fill("#pair-code", code); pg.click("#pair-go"); pg.wait_for_timeout(900)
    check("R3 real pairing code works and the dashboard opens", pg.is_visible("#app") and pg.get_attribute("#chip", "data-state") == "online", pg.get_attribute("#chip", "data-state"))
    home = pg.inner_text("#screen-home")
    check("R4 real laptop name shown", socket.gethostname() in home, home[:80])
    check("R5 real media state arrives (fake playerctl)", "Around the World" in home and "Daft Punk" in home)
    check("R6 real volume state arrives (fake wpctl)", pg.input_value("#screen-home input[type=range]") == "45")
    check("R7 default config: 7 apps, buttons present", "7 apps" in home)
    pg.click("#nav button[data-screen=controls]"); pg.wait_for_timeout(150)
    pg.click("#screen-controls .grid .tile >> nth=0"); pg.wait_for_timeout(350)
    cls_ = (pg.get_attribute("#screen-controls .grid .tile >> nth=0", "class") or "").split()
    check("R8 a deck button goes through the real registry and shows CONFIRMED (ok), not error", "ok" in cls_ and "err" not in cls_ and "pending" not in cls_, cls_)
    pg.click("[aria-label='Volume up']"); pg.wait_for_timeout(500)
    check("R9 volume up through the real code path shows no error", "error" not in (pg.get_attribute("#toast", "class") or ""))
    pg.click("#nav button[data-screen=apps]"); pg.click("#screen-apps .app-card >> nth=6"); pg.wait_for_timeout(500)   # spotify: no such program in the sandbox
    check("R10 a launch that fails on the laptop surfaces the real reason", "error" in (pg.get_attribute("#toast", "class") or "") and ("not found" in pg.inner_text("#toast") or "spotify" in pg.inner_text("#toast").lower()), pg.inner_text("#toast"))

    # devices: real endpoints, real permission rules
    pg.click("#nav button[data-screen=devices]"); pg.wait_for_timeout(500)
    check("R11 devices screen lists this phone from the real endpoint", pg.locator("#screen-devices .dev").count() == 1 and "Online now" in pg.inner_text("#screen-devices"))
    me_id = srv.auth.list_devices()[0]["id"]
    check("R12 shows the exact allow command with the real device id", f"phonedeck allow {me_id} manage" in pg.inner_text("#screen-devices"))
    other_code = call(srv.local_pairing_code(Req(None, LOCAL, path="/x")))["code"]
    other_token = call(srv.pair(Req({"code": other_code, "name": "Tablet"}, {})))["token"]; pg.wait_for_timeout(300)
    check("R13 without manage the new phone is NOT shown", pg.locator("#screen-devices .dev").count() == 1 and "Tablet" not in pg.inner_text("#screen-devices"))
    call(srv.local_set_cap(me_id, Req({"cap": "manage", "enabled": True}, LOCAL))); pg.wait_for_timeout(600)
    check("R14 granting manage on the laptop updates the open screen live", pg.locator("#screen-devices .dev").count() == 2 and "Tablet" in pg.inner_text("#screen-devices"), pg.inner_text("#screen-devices")[:200])
    pg.click("#screen-devices .dev >> nth=1"); pg.fill("#dev-name", "Kitchen tablet"); pg.click("text=Save name"); pg.wait_for_timeout(500)
    check("R15 rename persisted by the real backend", any(d["name"] == "Kitchen tablet" for d in srv.auth.list_devices()))
    # an actual live session for the tablet, so we can prove revocation cuts it
    tablet_ctx = b.new_context(viewport={'width': 390, 'height': 844}); tablet = tablet_ctx.new_page(); tablet.add_init_script(f"localStorage.setItem('phonedeck.token','{other_token}')"); tablet.goto(URL); tablet.wait_for_timeout(800)
    check("R16 second phone is connected and shown Online", tablet.get_attribute("#chip", "data-state") == "online")
    pg.wait_for_timeout(500)
    check("R17 first phone sees it come online live", "Online now" in pg.inner_text("#screen-devices .dev >> nth=1"))
    pg.click("#screen-devices .dev >> nth=1"); pg.click("text=Revoke access"); pg.click("#sheet >> button:text-is('Revoke')"); pg.wait_for_timeout(900)
    check("R18 revoking from the UI cuts the other phone's live session at once", tablet.is_visible("#pair") and tablet.evaluate("localStorage.getItem('phonedeck.token')") is None, tablet.get_attribute("#chip", "data-state"))
    check("R19 its token is dead on the laptop and the list updates", srv.auth.verify(other_token) is None and pg.locator("#screen-devices .dev").count() == 1)
    pg.click("text=Pair a new device"); pg.wait_for_timeout(500)
    sheet = pg.inner_text("#sheet"); m = __import__("re").search(r"(\d{3}) (\d{3})", sheet)
    check("R20 phone creates a real pairing code that works", bool(m) and call(srv.pair(Req({"code": m.group(1)+m.group(2), "name": "Third"}, {})))["token"] is not None, sheet[:80])
    pg.wait_for_timeout(700)
    check("R21 pairing dialog closes itself when the new phone pairs", pg.is_hidden("#sheet"), pg.inner_text("#sheet")[:60])
    # self-unpair
    pg.click("#nav button[data-screen=settings]"); pg.click("text=Unpair this phone"); pg.click("#sheet >> button:text-is('Unpair')"); pg.wait_for_timeout(700)
    check("R22 unpairing revokes on the real laptop and returns to pairing", pg.is_visible("#pair") and srv.auth.verify(pg.evaluate("localStorage.getItem('phonedeck.token')") or "") is None and me_id not in [d["id"] for d in srv.auth.list_devices()])
    b.close()
# Expected noise only: the deliberate wrong code in R2 (exactly one HTTP 400), and the fake album-art URL that cannot be fetched offline.
rest = [e for e in ERRS if "ERR_NAME_NOT_RESOLVED" not in e]
expected_400 = [e for e in rest if "status of 400" in e]
rest = [e for e in rest if "status of 400" not in e]
check("R99 no unexpected console/page errors (one expected 400 from the wrong-code test)", not rest and len(expected_400) == 1, (rest[:4], len(expected_400)))
bad = [k for k, v in R.items() if not v]
for k, v in R.items(): print("PASS" if v else "FAIL", k)
print(f"\n{len(R)-len(bad)}/{len(R)} passed"); sys.exit(1 if bad else 0)
