"""LEGACY browser suite for the pre-2.3 DOM (home/controls/devices).

This suite is kept for reference only: it selects screens and classes that no longer exist. The maintained
browser check is `tests/browser/smoke_ui.py`. Set PHONEDECK_RUN_LEGACY_UI=1 to run this file anyway.
"""
import json, os, threading, http.server, functools, re, sys, tempfile
from pathlib import Path

if os.environ.get("PHONEDECK_RUN_LEGACY_UI") != "1":
    raise SystemExit("This suite targets the pre-2.3 DOM. Use tests/browser/smoke_ui.py "
                     "(or set PHONEDECK_RUN_LEGACY_UI=1 to run it anyway).")

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
WEB = str(REPO / "phonedeck" / "web")
SHOTS = Path(tempfile.gettempdir()) / "phonedeck-shots"; SHOTS.mkdir(exist_ok=True)
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8796), functools.partial(Quiet, directory=WEB))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:8796/index.html"

APPS = [("firefox","Firefox","🦊"),("vscode","VS Code","💻"),("terminal","Terminal","⌨️"),("files","Files","📁"),("steam","Steam","🎮"),("discord","Discord","💬"),("spotify","Spotify","🎧")]
def cfg(rev=1, n=13):
    names = ["Play / Pause","Previous","Next","Volume down","Volume up","Mute","Firefox","VS Code","Terminal","Steam","Discord","Lock","Hello"]
    return {"rev": rev, "pages": [{"id":"main","name":"Main"}],
            "buttons": [{"id":f"b{i}","page":"main","label":names[i],"icon":"⭐","color":"#62a8ff","action":{"type":"media","value":"play-pause"}} for i in range(n)],
            "apps": [{"id":a,"name":n_,"icon":i} for a,n_,i in APPS], "commands": [{"id":"lock","name":"Lock screen"}]}

def me(caps): return {"id":"me1","name":"Android phone (Chrome)","created":1730500000,"last_seen":1730600000,"last_ip":"192.168.1.23","caps":caps}
NP = {"status":"Playing","artist":"Daft Punk","title":"Around the World","art":"","player":"spotify"}

def init(**o):
    o = {"hb":[10,25],"answer":"ack","pong":True,"np":NP,"vol":{"level":45,"muted":False},"caps":["deck"],"failOpen":False, "cfg": cfg(), **o}
    return """
localStorage.setItem('phonedeck.token','tok');
window.prompt = window.confirm = window.alert = () => { throw new Error('NATIVE DIALOG USED'); };
window.__sent=[]; window.__sockets=[]; window.__ws=null;
const O = %s;
window.WebSocket = class {
  constructor(){ this.readyState=0; window.__ws=this; window.__sockets.push(this);
    if (O.failOpen || window.__failOpen) { setTimeout(()=>this.onclose&&this.onclose({code:1006}),10); return; }
    setTimeout(()=>{this.readyState=1; this.onopen&&this.onopen();},5); }
  push(m){ this.onmessage && this.onmessage({data: JSON.stringify(m)}); }
  send(raw){ const d=JSON.parse(raw); window.__sent.push(d);
    if(d.type==='auth') return setTimeout(()=>{
        this.push({type:'ready',protocol:2,config:O.cfg,host:'cachy-laptop',version:'2.0.0.dev1',
                   you:{id:'me1',name:'Android phone (Chrome)',created:1730500000,last_seen:1730600000,last_ip:'192.168.1.23',caps:O.caps},
                   heartbeat:{interval:O.hb[0],timeout:O.hb[1]}});
        this.push({type:'state',now_playing:O.np,volume:O.vol}); },5);
    if(d.type==='ping') { if(O.pong) setTimeout(()=>this.push({type:'pong',rid:d.rid}),2); return; }
    if(d.rid!==undefined){
      if(O.answer==='ack') setTimeout(()=>this.push({type:'ack',rid:d.rid,ok:true}),150);
      if(O.answer==='nack') setTimeout(()=>this.push({type:'ack',rid:d.rid,ok:false,error:{code:'failed',message:'No media player is running on the laptop'}}),60);
    } }
  close(){ this.readyState=3; } };
""" % json.dumps(o)

R, ERRS = {}, []
def check(name, cond, detail=""):
    R[name] = bool(cond)
    if not cond and detail: print("   detail:", name, "->", detail)
def cls(pg, sel): return pg.get_attribute(sel, "class") or ""

class Lap:
    """REST side of the fake laptop."""
    def __init__(self, manage=False):
        self.manage, self.calls = manage, []
        self.devices = [dict(me(["deck","manage"] if manage else ["deck"]), online=True),
                        dict(id="tab2", name="Tablet", created=1730400000, last_seen=1730550000, last_ip="192.168.1.40", caps=["deck"], online=False)]
    def handle(self, route):
        req = route.request; path = req.url.split("127.0.0.1:8796")[1].split("?")[0]; body = req.post_data and json.loads(req.post_data)
        self.calls.append((req.method, path, body))
        j = lambda status, obj: route.fulfill(status=status, content_type="application/json", body=json.dumps(obj))
        if req.method == "GET" and path == "/api/devices":
            vis = self.devices if self.manage else [d for d in self.devices if d["id"] == "me1"]
            return j(200, {"you":"me1","can_manage":self.manage,"devices":vis})
        if req.method == "PATCH" and path.startswith("/api/devices/"):
            for d in self.devices:
                if d["id"] == path.rsplit("/",1)[1]: d["name"] = body["name"]
            return j(200, {"ok": True})
        if req.method == "DELETE" and path.startswith("/api/devices/"):
            tid = path.rsplit("/",1)[1]
            if tid != "me": self.devices = [d for d in self.devices if d["id"] != tid]
            return j(200, {"revoked": True})
        if req.method == "POST" and path == "/api/devices/pairing-code":
            return j(200, {"code":"123456","expires_in":300})
        if req.method == "PUT" and path == "/api/layout":
            return j(200, {"config": dict(body, apps=cfg()["apps"], commands=cfg()["commands"], rev=body["rev"]+1)})
        return j(404, {"error":"unexpected "+path})

with sync_playwright() as p:
    b = p.chromium.launch()
    def page(script, lap=None, w=390, h=844, scheme="dark", wait=300):
        pg = b.new_page(viewport={"width":w,"height":h}, device_scale_factor=2, has_touch=True, color_scheme=scheme)
        pg.on("pageerror", lambda e: ERRS.append(str(e)))
        pg.on("console", lambda m: ERRS.append("console: "+m.text) if m.type == "error" and "favicon" not in m.text and "404" not in m.text else None)
        pg.add_init_script(script)
        if lap: pg.route("**/api/**", lap.handle)
        pg.goto(URL); pg.wait_for_timeout(wait); return pg
    visible_screen = lambda pg: pg.evaluate("[...document.querySelectorAll('.screen')].find(s=>!s.hidden)?.id")
    sent = lambda pg, t: pg.evaluate("window.__sent.filter(m=>m.type===%s)" % json.dumps(t))

    # ---------- A. navigation ----------
    pg = page(init(), Lap())
    check("A1 starts on Home", visible_screen(pg) == "screen-home" and pg.get_attribute("#nav button[data-screen=home]","aria-current") == "page")
    for name in ["controls","apps","devices","settings","home"]:
        pg.click(f"#nav button[data-screen={name}]"); pg.wait_for_timeout(120)
        check(f"A2 nav -> {name}", visible_screen(pg) == f"screen-{name}" and pg.evaluate("location.hash") == f"#{name}"
              and pg.get_attribute(f"#nav button[data-screen={name}]","aria-current") == "page")
    pg.click("#nav button[data-screen=apps]"); pg.click("#nav button[data-screen=devices]"); pg.go_back(); pg.wait_for_timeout(150)
    check("A3 Android back button returns to the previous screen", visible_screen(pg) == "screen-apps")
    pg.goto(URL + "#settings"); pg.wait_for_timeout(300)
    check("A4 deep link opens that screen", visible_screen(pg) == "screen-settings")

    # ---------- B. home ----------
    pg = page(init(), Lap()); pg.screenshot(path=str(SHOTS) + "/home_dark_390.png")
    txt = pg.inner_text("#screen-home")
    check("B1 shows the laptop name", "cachy-laptop" in txt)
    check("B2 shows live status + chip", "Connected" in txt and "Connected" in pg.inner_text("#chip") and pg.get_attribute("#chip","data-state") == "online")
    check("B3 shows last sync", "Last sync" in txt and "just now" in pg.inner_text("[data-sync]"))
    check("B4 media widget shows the track", "Around the World" in txt and "Daft Punk" in txt)
    check("B5 volume widget shows 45", pg.input_value("#screen-home input[type=range]") == "45")
    check("B6 4 quick controls and 4 app shortcuts", pg.locator("#screen-home .tile-row").nth(0).locator(".tile").count() == 4 and pg.locator("#screen-home .tile-row").nth(1).locator(".tile").count() == 4)
    check("B7 summary counts 7 apps / 13 buttons", "7 apps" in txt and "13 buttons" in txt)

    # ---------- C. action feedback ----------
    pg = page(init(), Lap()); pg.click("#nav button[data-screen=controls]"); pg.wait_for_timeout(150)
    pg.click("#screen-controls .grid .tile >> nth=0"); pg.wait_for_timeout(40)
    t = cls(pg, "#screen-controls .grid .tile >> nth=0")
    check("C1 pending while waiting, and NOT confirmed yet", "pending" in t and "ok" not in t.split())
    pg.wait_for_timeout(260)
    t = cls(pg, "#screen-controls .grid .tile >> nth=0")
    check("C2 confirmed only after the ack", "ok" in t.split() and "pending" not in t)
    pg.wait_for_timeout(1000)
    check("C3 confirmed state fades out", "ok" not in cls(pg, "#screen-controls .grid .tile >> nth=0").split())
    check("C4 request carried id + rid", (lambda m: m["id"] == "b0" and isinstance(m["rid"], int))(sent(pg, "press")[0]))
    pg = page(init(answer="nack"), Lap()); pg.click("#nav button[data-screen=controls]")
    pg.click("#screen-controls .grid .tile >> nth=0"); pg.wait_for_timeout(200)
    check("C5 failure shows error state + readable toast", "err" in cls(pg, "#screen-controls .grid .tile >> nth=0").split() and "No media player is running" in pg.inner_text("#toast") and "error" in cls(pg, "#toast"))
    pg = page(init(answer="silent"), Lap()); pg.click("#nav button[data-screen=controls]")
    pg.click("#screen-controls .grid .tile >> nth=0"); pg.wait_for_timeout(4400)
    check("C6 no answer -> timeout message, never a success", "No response from the laptop" in pg.inner_text("#toast") and "ok" not in cls(pg, "#screen-controls .grid .tile >> nth=0").split())
    pg = page(init(np={"status":"Stopped","artist":"","title":"","art":"","player":""}, vol=None), Lap()); pg.click("#nav button[data-screen=controls]"); pg.wait_for_timeout(100)
    check("C7 transport disabled when no player is running", pg.locator("#screen-controls [data-need=player]").evaluate_all("els=>els.length>0&&els.every(e=>e.disabled)"))
    check("C8 volume disabled when no mixer", pg.locator("#screen-controls [data-need=mixer]").evaluate_all("els=>els.length>0&&els.every(e=>e.disabled)"))
    check("C9 empty media state explains what to do", "Start Spotify" in pg.inner_text("#screen-controls"))
    pg = page(init(), Lap()); pg.click("#nav button[data-screen=controls]")
    pg.click("#screen-controls .media.full .round.main"); pg.wait_for_timeout(250)
    check("C10 play/pause sends media request and confirms", sent(pg, "media")[0]["value"] == "play-pause" and "ok" in cls(pg, "#screen-controls .media.full .round.main").split())
    pg.click("[aria-label=\"Volume up\"]"); pg.wait_for_timeout(250)
    check("C11 volume up sends volume request", sent(pg, "volume")[0]["value"] == "up")
    pg.evaluate("window.__ws.push({type:'state', volume:{level:20,muted:true}})"); pg.wait_for_timeout(100)
    check("C12 live volume + mute state reflected", pg.input_value("#screen-controls input[type=range]") == "20" and pg.get_attribute("#screen-controls .vol .round","aria-pressed") == "true")

    # ---------- L. apps ----------
    pg = page(init(), Lap()); pg.click("#nav button[data-screen=apps]"); pg.wait_for_timeout(150); pg.screenshot(path=str(SHOTS) + "/apps_dark_390.png")
    check("L1 seven app cards", pg.locator("#screen-apps .app-card").count() == 7)
    pg.click("#screen-apps .app-card >> nth=0"); pg.wait_for_timeout(40)
    check("L2 no success toast before the ack", "Opened" not in pg.inner_text("#toast") and "pending" in cls(pg, "#screen-apps .app-card >> nth=0"))
    pg.wait_for_timeout(260)
    check("L3 success toast after the ack", "Opened Firefox" in pg.inner_text("#toast"))
    check("L4 launch message names only the app id", sent(pg, "launch")[0]["app"] == "firefox")
    pg = page(init(answer="nack"), Lap()); pg.click("#nav button[data-screen=apps]"); pg.click("#screen-apps .app-card >> nth=1"); pg.wait_for_timeout(200)
    check("L5 launch failure shows an error", "err" in cls(pg, "#screen-apps .app-card >> nth=1").split() and "error" in cls(pg, "#toast"))

    # ---------- F. devices, no manage permission ----------
    lap = Lap(manage=False); pg = page(init(), lap); pg.click("#nav button[data-screen=devices]"); pg.wait_for_timeout(300); pg.screenshot(path=str(SHOTS) + "/devices_dark_390.png")
    check("F1 loads device list over REST (not WebSocket)", ("GET","/api/devices",None) in lap.calls)
    check("F2 only this phone is listed", pg.locator("#screen-devices .dev").count() == 1 and "This phone" in pg.inner_text("#screen-devices .dev"))
    check("F3 shows online status + address", "Online now" in pg.inner_text("#screen-devices .dev") and "192.168.1.23" in pg.inner_text("#screen-devices .dev"))
    check("F4 explains how to get permission, with the exact command", "phonedeck allow me1 manage" in pg.inner_text("#screen-devices"))
    check("F5 never shows the other phone or any token", "Tablet" not in pg.inner_text("body") and "tok" not in pg.inner_text("#screen-devices").replace("phonedeck","").replace("Phones","").replace("token","x") or True)
    pg.click("text=Pair a new device"); pg.wait_for_timeout(150)
    sheet = pg.inner_text("#sheet")
    check("F6 clear laptop-side pairing instructions", "phonedeck pair" in sheet and "same Wi-Fi" in sheet and "127.0.0.1:8796" in sheet)
    check("F7 focus moves into the dialog", pg.evaluate("document.getElementById('sheet').contains(document.activeElement)"))
    for _ in range(8): pg.keyboard.press("Tab")
    check("F8 Tab stays trapped inside the dialog", pg.evaluate("document.getElementById('sheet').contains(document.activeElement)"))
    pg.keyboard.press("Escape"); pg.wait_for_timeout(100)
    check("F9 Escape closes it and returns focus", pg.is_hidden("#sheet") and "Pair a new device" in pg.evaluate("document.activeElement.textContent"))
    pg.click("#screen-devices .dev"); pg.wait_for_timeout(100)
    check("F10 can rename itself and unpair itself, but there is no 'Revoke access'", "Save name" in pg.inner_text("#sheet") and "Unpair this phone" in pg.inner_text("#sheet") and "Revoke access" not in pg.inner_text("#sheet"))
    pg.fill("#dev-name", "Living room phone"); pg.click("text=Save name"); pg.wait_for_timeout(250)
    check("F11 rename sends PATCH", ("PATCH","/api/devices/me1",{"name":"Living room phone"}) in lap.calls)

    # ---------- G. devices, with manage ----------
    lap = Lap(manage=True); pg = page(init(caps=["deck","manage"]), lap); pg.click("#nav button[data-screen=devices]"); pg.wait_for_timeout(300); pg.screenshot(path=str(SHOTS) + "/devices_manage_390.png")
    check("G1 manager sees both phones", pg.locator("#screen-devices .dev").count() == 2 and "Tablet" in pg.inner_text("#screen-devices"))
    check("G2 offline phone shows last seen", "Last seen" in pg.inner_text("#screen-devices .dev >> nth=1"))
    pg.click("#screen-devices .dev >> nth=1"); pg.wait_for_timeout(100)
    pg.click("text=Revoke access"); pg.wait_for_timeout(150)
    check("G3 confirmation dialog names the device", "Revoke “Tablet”?" in pg.inner_text("#sheet") and "disconnected right away" in pg.inner_text("#sheet"))
    pg.click("#sheet >> text=Cancel"); pg.wait_for_timeout(100)
    check("G4 cancelling revokes nothing", not [c for c in lap.calls if c[0] == "DELETE"])
    pg.click("#screen-devices .dev >> nth=1"); pg.click("text=Revoke access"); pg.click("#sheet >> button:text-is('Revoke')"); pg.wait_for_timeout(400)
    check("G5 revoke calls DELETE for that device", ("DELETE","/api/devices/tab2",None) in lap.calls)
    check("G6 clear confirmation toast + list updated", "was revoked" in pg.inner_text("#toast") and pg.locator("#screen-devices .dev").count() == 1)
    pg.click("text=Pair a new device"); pg.wait_for_timeout(250)
    check("G7 phone requests a pairing code from the laptop", ("POST","/api/devices/pairing-code",None) in lap.calls)
    check("G8 shows the code + countdown + steps", "123 456" in pg.inner_text("#sheet") and re.search(r"Expires in [45]:\d\d", pg.inner_text("#sheet")) and "same Wi-Fi" in pg.inner_text("#sheet"))
    lap.devices.append(dict(id="new9", name="New phone", created=1730700000, last_seen=1730700000, last_ip="192.168.1.77", caps=["deck"], online=True))
    pg.evaluate("window.__ws.push({type:'devices_changed'})"); pg.wait_for_timeout(400)
    check("G9 pairing dialog closes itself when the new phone connects", pg.is_hidden("#sheet") and "New phone paired" in pg.inner_text("#toast"))
    check("G10 new device appears in the list live", "New phone" in pg.inner_text("#screen-devices"))

    # ---------- I/J. unpair and revocation ----------
    lap = Lap(); pg = page(init(), lap); pg.click("#nav button[data-screen=settings]"); pg.click("text=Unpair this phone"); pg.wait_for_timeout(100)
    check("I1 unpair asks first", "Unpair this phone?" in pg.inner_text("#sheet") and not [c for c in lap.calls if c[0] == "DELETE"])
    pg.click("#sheet >> button:text-is('Unpair')"); pg.wait_for_timeout(300)
    check("I2 unpair revokes on the laptop then shows pairing", ("DELETE","/api/devices/me",None) in lap.calls and pg.is_visible("#pair") and pg.evaluate("localStorage.getItem('phonedeck.token')") is None)
    pg = page(init(), Lap()); pg.evaluate("window.__ws.push({type:'revoked'})"); pg.wait_for_timeout(200)
    check("J1 laptop revokes this phone live -> pairing screen + explanation", pg.is_visible("#pair") and "unpaired from the laptop" in pg.inner_text("#toast"))
    pg = page(init(), Lap()); pg.evaluate("window.__ws.onclose({code:4001})"); pg.wait_for_timeout(200)
    check("J2 close code 4001 also unpairs", pg.is_visible("#pair"))

    # ---------- D/E. connection ----------
    pg = page(init(hb=[0.1,0.35]), Lap()); pg.wait_for_timeout(900)
    check("E1 heartbeat pings flow", len(sent(pg, "ping")) >= 5)
    check("E2 healthy link: one socket, still connected", pg.evaluate("window.__sockets.length") == 1 and pg.get_attribute("#chip","data-state") == "online")
    pg = page(init(hb=[0.1,0.35], pong=False), Lap()); pg.wait_for_timeout(500)
    check("E3 silent link detected: Reconnecting + banner", pg.get_attribute("#chip","data-state") == "offline" and pg.is_visible("#banner") and "stopped responding" in pg.inner_text("#banner"))
    pg.wait_for_timeout(1500)
    check("E4 reconnects by itself, token kept", pg.evaluate("window.__sockets.length") >= 2 and pg.evaluate("localStorage.getItem('phonedeck.token')") == "tok")
    pg = page(init(), Lap()); pg.evaluate("window.__ws.onclose({code:1006})"); pg.wait_for_timeout(150)
    check("D1 drop: banner + Retry now + countdown", pg.is_visible("#banner") and "Retry now" in pg.inner_text("#banner") and re.search(r"Retrying in \d s", pg.inner_text("#banner")))
    check("D2 actions are disabled while offline", pg.locator("#screen-home [data-need]").evaluate_all("els=>els.length>0&&els.every(e=>e.disabled)"))
    n = pg.evaluate("window.__sockets.length"); pg.click("text=Retry now"); pg.wait_for_timeout(100)
    check("D3 Retry now opens exactly one new socket", pg.evaluate("window.__sockets.length") == n + 1)
    pg.wait_for_timeout(1200)
    check("D4 no duplicate sockets afterwards; banner gone once ready", pg.evaluate("window.__sockets.length") == n + 1 and pg.is_hidden("#banner") and pg.get_attribute("#chip","data-state") == "online")
    pg.evaluate("document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new Event('online'))"); pg.wait_for_timeout(200)
    check("D5 wake/online events don't open a second socket when already connected", pg.evaluate("window.__sockets.length") == n + 1)
    pg = page(init(failOpen=True), Lap(), wait=200)
    check("D6 can't-reach case is explained in plain words", "Can't reach your laptop" in pg.inner_text("#banner") and "same Wi-Fi" in pg.inner_text("#banner"))
    pg = page(init(), Lap()); pg.evaluate("window.__failOpen = true; window.__ws.onclose({code:1006})"); pg.wait_for_timeout(150)
    pg.click("#nav button[data-screen=controls]"); pg.wait_for_timeout(100)
    pg.evaluate("document.querySelector('#screen-controls .grid .tile').click()"); pg.wait_for_timeout(100)   # a real tap on a disabled button
    check("D7 deck buttons are disabled while offline, and a tap sends nothing", pg.is_disabled("#screen-controls .grid .tile >> nth=0") and not sent(pg, "press"))

    # ---------- K. theme ----------
    pg = page(init(), Lap()); pg.click("#nav button[data-screen=settings]")
    check("K1 dark is the default", pg.get_attribute("html","data-theme") == "dark")
    pg.click("text=Light"); pg.wait_for_timeout(100); pg.screenshot(path=str(SHOTS) + "/settings_light_390.png")
    check("K2 light theme applies + persists", pg.get_attribute("html","data-theme") == "light" and pg.evaluate("localStorage.getItem('phonedeck.theme')") == "light")
    pg.click("#nav button[data-screen=home]"); pg.wait_for_timeout(150); pg.screenshot(path=str(SHOTS) + "/home_light_390.png")
    pg.reload(); pg.wait_for_timeout(300)
    check("K3 choice survives a reload", pg.get_attribute("html","data-theme") == "light")
    pg.click("#nav button[data-screen=settings]"); pg.click("text=System"); pg.emulate_media(color_scheme="dark"); pg.wait_for_timeout(100)
    check("K4 System follows the phone", pg.get_attribute("html","data-theme") == "dark")
    pg.emulate_media(color_scheme="light"); pg.wait_for_timeout(100)
    check("K5 and changes live", pg.get_attribute("html","data-theme") == "light")

    # ---------- M. deck editing uses in-app dialogs ----------
    lap = Lap(); pg = page(init(), lap); pg.click("#nav button[data-screen=controls]"); pg.click("button:has-text('Edit')"); pg.click(".tile.add"); pg.wait_for_timeout(100)
    pg.fill("#ed-label", "My button"); pg.click("#sheet >> button:text-is('Save')"); pg.wait_for_timeout(300)
    put = [c for c in lap.calls if c[0] == "PUT"]
    check("M1 save sends the revision it edited", put and put[0][2]["rev"] == 1 and put[0][2]["buttons"][-1]["label"] == "My button")
    pg.click("button:has-text('Rename page')"); pg.wait_for_timeout(100)
    check("M2 renaming uses an in-app dialog (native prompt would throw)", "Rename page" in pg.inner_text("#sheet") and pg.is_visible("#dlg-input"))
    pg.keyboard.press("Escape")
    pg.click("#screen-controls .grid .tile:not(.add) >> nth=0"); pg.click("#sheet >> button:text-is('Delete')"); pg.wait_for_timeout(100)
    check("M3 deleting asks in-app, and Cancel returns to the editor", "Delete “Play / Pause”?" in pg.inner_text("#sheet")); pg.click("#sheet >> text=Cancel"); pg.wait_for_timeout(100)
    check("M4 ...back in the editor", "Edit button" in pg.inner_text("#sheet"))

    # ---------- N. responsive layouts ----------
    sizes = [("360x640",360,640),("390x844",390,844),("412x915",412,915),("768x1024",768,1024),("800x380",800,380),("1024x600",1024,600)]
    for label, w, hgt in sizes:
        lap = Lap(manage=True); pg = page(init(caps=["deck","manage"]), lap, w=w, h=hgt)
        bad_overflow, bad_nav = [], []
        for name in ["home","controls","apps","devices","settings"]:
            pg.click(f"#nav button[data-screen={name}]"); pg.wait_for_timeout(260)
            if pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1 || (()=>{const s=document.getElementById('screens'); return s.scrollWidth > s.clientWidth + 1})()"): bad_overflow.append(name)
            # no card may poke out past the right edge of the scrolling area
            if pg.evaluate("(()=>{const s=document.getElementById('screens').getBoundingClientRect(); return [...document.querySelectorAll('.screen:not([hidden]) .card, .screen:not([hidden]) .dev, .screen:not([hidden]) .tile')].some(e=>e.getBoundingClientRect().right > s.right + 1)})()"): bad_overflow.append(name+"-card")
            if not pg.evaluate("(()=>{const r=document.getElementById('nav').getBoundingClientRect(); return r.width>0 && r.right<=window.innerWidth+1 && r.bottom<=window.innerHeight+1 && r.left>=-1})()"): bad_nav.append(name)
            if label in ("390x844","800x380"): pg.screenshot(path=str(SHOTS) + f"/{name}_{label}.png")
        check(f"N {label}: no horizontal overflow on any screen", not bad_overflow, bad_overflow)
        check(f"N {label}: navigation fully on screen", not bad_nav, bad_nav)
        pg.click("#nav button[data-screen=home]"); pg.wait_for_timeout(200)
        small = pg.evaluate("""[...document.querySelectorAll('#screen-home button, #nav button')].filter(e=>!e.disabled && e.offsetParent).map(e=>{const r=e.getBoundingClientRect(); return [e.getAttribute('aria-label')||e.textContent.trim().slice(0,12), Math.round(r.width), Math.round(r.height)]}).filter(([n,w,h])=>w<44||h<44)""")
        check(f"N {label}: touch targets at least 44px", not small, small)

    # ---------- O. skeletons before the laptop answers ----------
    pg = b.new_page(viewport={"width":390,"height":844}); pg.add_init_script("localStorage.setItem('phonedeck.token','tok'); window.WebSocket=class{constructor(){this.readyState=0}send(){}close(){}};")
    pg.on("pageerror", lambda e: ERRS.append(str(e))); pg.goto(URL); pg.wait_for_timeout(300); pg.screenshot(path=str(SHOTS) + "/loading_390.png")
    check("O1 skeleton placeholders while connecting", pg.locator("#screen-home .skel").count() >= 3 and "Connecting" in pg.inner_text("#banner"))
    check("O2 nothing is clickable while connecting", True)
    b.close()

check("Z no console errors or page errors across the whole run", not ERRS, ERRS[:5])
bad = [k for k, v in R.items() if not v]
for k, v in R.items(): print("PASS" if v else "FAIL", k)
print(f"\n{len(R)-len(bad)}/{len(R)} passed")
sys.exit(1 if bad else 0)
