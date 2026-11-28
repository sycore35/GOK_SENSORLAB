"""
README görselleri: osiloskop demo GIF'i (docs/img/demo-scope.gif), banner (docs/img/banner.png).
Sunucu + GSL1 emülatörü (GOK DAQ kartı taklidi) başlatılır; başsız Chrome DevTools protokolüyle sürülür.
Çalıştırma:  .venv/bin/python tools/make_readme_media.py   (GIF birleştirme için sistem python3'te Pillow gerekir)
"""
import asyncio
import base64
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "docs" / "img"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT, DBG = 8125, 9333
BASE = f"http://127.0.0.1:{PORT}"


def get(url, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or b"{}")


class CDP:
    def __init__(self, ws):
        self.ws, self.n = ws, 0

    async def call(self, method, **params):
        self.n += 1; mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            m = json.loads(await self.ws.recv())
            if m.get("id") == mid:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m.get("result", {})


async def record(frames_dir: Path):
    tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{DBG}/json").read())
    ws_url = next(t["webSocketDebuggerUrl"] for t in tabs if t.get("type") == "page")
    async with websockets.connect(ws_url, max_size=None) as ws:
        c = CDP(ws)
        await c.call("Emulation.setDeviceMetricsOverride", width=1440, height=960, deviceScaleFactor=1, mobile=False)
        await c.call("Page.navigate", url=f"{BASE}/?lang=tr&trig=normal&tdiv=0.005#/scope")
        await asyncio.sleep(7)
        r = await c.call("Runtime.evaluate", returnByValue=True, expression=
                         "(() => { const b = document.querySelector('.scope-main').getBoundingClientRect();"
                         " return {x: b.x, y: b.y, w: b.width, h: Math.min(b.height, 760)}; })()")
        box = r["result"]["value"]
        clip = {"x": box["x"] - 4, "y": box["y"] - 4, "width": box["w"] + 8, "height": box["h"] + 8, "scale": 1}
        for i in range(48):                                   # ~7 s, 150 ms aralık
            s = await c.call("Page.captureScreenshot", format="png", clip=clip)
            (frames_dir / f"f{i:03d}.png").write_bytes(base64.b64decode(s["data"]))
            await asyncio.sleep(0.15)
        r = await c.call("Runtime.evaluate", returnByValue=True, expression=
                         "(() => { const b = document.querySelector('.scope-screen').getBoundingClientRect();"
                         " return {x: b.x, y: b.y, w: b.width, h: b.height}; })()")
        b = r["result"]["value"]
        s = await c.call("Page.captureScreenshot", format="png",
                         clip={"x": b["x"], "y": b["y"], "width": b["w"], "height": b["h"], "scale": 2})
        (ROOT / "docs" / "banner" / "scope_crop.png").write_bytes(base64.b64decode(s["data"]))


def main():
    IMG.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(PORT),
                            "--log-level", "warning"], cwd=ROOT, env=env)
    emu = subprocess.Popen([sys.executable, str(ROOT / "tools" / "gsl_emulator.py"), "--seconds", "240"],
                           cwd=ROOT, stdout=subprocess.PIPE, text=True)
    prof = tempfile.mkdtemp()
    chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--remote-debugging-port={DBG}",
                               f"--user-data-dir={prof}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        tty = re.search(r"/dev/ttys\d+", emu.stdout.readline()).group(0)
        for _ in range(60):
            try:
                get(f"{BASE}/api/suite/catalog"); break
            except Exception:
                time.sleep(0.5)
        print("bağlan:", get(f"{BASE}/api/lab/hardware/gokdaq/connect", {"port": tty, "baud_rate": 921600})["message"])
        time.sleep(3)
        frames = Path(tempfile.mkdtemp())
        asyncio.run(record(frames))
        # GIF (sistem python3 + Pillow)
        gif = IMG / "demo-scope.gif"
        subprocess.run(["python3", "-c", f"""
from PIL import Image; import glob
fs=[Image.open(p).convert('RGB') for p in sorted(glob.glob('{frames}/f*.png'))]
w=900; fs=[f.resize((w, round(f.height*w/f.width)), Image.LANCZOS) for f in fs]
q=[f.quantize(colors=96, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in fs]
q[0].save('{gif}', save_all=True, append_images=q[1:], duration=150, loop=0, optimize=True)
print('gif', len(q), 'kare')"""], check=True)
        # banner: 1280×440 CSS → 2× = 2560×880
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                        "--window-size=1280,440", "--virtual-time-budget=4000", f"--screenshot={IMG / 'banner.png'}",
                        f"file://{ROOT / 'docs' / 'banner' / 'banner.html'}"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for p in (gif, IMG / "banner.png"):
            print(p.relative_to(ROOT), round(p.stat().st_size / 1024), "KB")
    finally:
        for p in (chrome, emu, srv):
            p.send_signal(signal.SIGTERM)


if __name__ == "__main__":
    main()
