"""
collect_roblox_login.py -- collect captcha challenge data from Roblox login.

Drives a real (headed) Chrome for Testing through a local xray HTTP proxy:
  1. open https://www.roblox.com/login
  2. type username / password, submit
  3. while the captcha challenge is visible, every N ms save:
       - page screenshot (PNG)
       - innerText + bounding rects of every frame and of #px-captcha
       - network responses for auth.roblox.com / challenge / px-cloud
  4. when login succeeds, save the .ROBLOSECURITY cookie (for analysis only)

Output: <out>/frames/<ts>.png, <out>/events.jsonl, <out>/meta.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

DEFAULT_CHROME = os.path.join(
    os.environ.get("LOCALAPPDATA", ""),
    r"PuppeteerSharp\Chrome\Win64-124.0.6367.201\chrome-win64\chrome.exe",
)

PROBE_JS = r"""
() => {
  const out = {t: Date.now(), url: location.href, frames: [], px: null, active: document.activeElement ? document.activeElement.tagName : null};
  try {
    const e = document.querySelector('#px-captcha');
    if (e) {
      const r = e.getBoundingClientRect();
      const cs = getComputedStyle(e);
      out.px = {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), disp: cs.display, vis: cs.visibility, html: e.innerHTML.slice(0, 1200)};
    }
  } catch (err) { out.pxErr = String(err); }
  return out;
}
"""

FRAME_JS = r"""
() => {
  const btns = [];
  try {
    document.querySelectorAll('[role=button],button').forEach(function (b) {
      const r = b.getBoundingClientRect();
      if (r.width > 30 && r.height > 10) {
        const cs = getComputedStyle(b);
        btns.push({txt: (b.innerText || '').replace(/\s+/g, ' ').slice(0, 140), x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), disp: cs.display, op: cs.opacity, bg: cs.backgroundColor});
      }
    });
  } catch (err) {}
  return {text: document.body ? (document.body.innerText || '').slice(0, 600) : '', btns: btns};
}
"""


async def collect(args: argparse.Namespace) -> int:
    out = Path(args.out)
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    events = open(out / "events.jsonl", "a", encoding="utf-8")
    meta: dict = {"user": args.user, "started": time.time(), "proxy": args.proxy, "frames": [], "net": []}

    cdp_port = args.cdp_port
    prof = out / "profile"
    proc = subprocess.Popen(
        [
            args.chrome,
            f"--remote-debugging-port={cdp_port}",
            "--user-data-dir=" + str(prof),
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            f"--proxy-server=http://127.0.0.1:{args.proxy}",
            f"--window-size={args.width},{args.height}",
            "--lang=en-US",
            "https://www.roblox.com/login",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    await asyncio.sleep(7)

    async with async_playwright() as ap:
        browser = await ap.chromium.connect_over_cdp(f"http://127.0.0.1:{cdp_port}", timeout=15000)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()

        def on_response(r):
            u = r.url
            if any(k in u for k in ("auth.roblox.com", "challenge", "px-cloud", "/login", "proof-of-work")):
                rec = {"t": time.time(), "status": r.status, "url": u[:200]}
                meta["net"].append(rec)
                events.write(json.dumps({"kind": "net", **rec}) + "\n")

        page.on("response", on_response)
        page.on("requestfailed", lambda r: events.write(json.dumps({"kind": "netfail", "t": time.time(), "url": r.url[:200], "err": str(r.failure)}) + "\n"))

        await page.wait_for_selector("#login-username", timeout=30000)
        await page.wait_for_timeout(1500)
        await page.fill("#login-username", args.user)
        await page.fill("#login-password", args.password)
        await page.wait_for_timeout(300)
        await page.press("#login-password", "Enter")
        events.write(json.dumps({"kind": "submit", "t": time.time()}) + "\n")

        deadline = time.time() + args.duration
        i = 0
        cookie = None
        while time.time() < deadline:
            await asyncio.sleep(args.interval)
            i += 1
            ck = [c for c in await ctx.cookies("https://www.roblox.com") if c["name"] == ".ROBLOSECURITY"]
            if ck and len(ck[0]["value"]) > 50:
                cookie = ck[0]["value"]
            shot = frames_dir / f"frame_{int(time.time()*1000)}_{i:04d}.png"
            try:
                await page.screenshot(path=str(shot))
            except Exception as e:
                events.write(json.dumps({"kind": "screenshot_err", "err": str(e)[:120]}) + "\n")
            probe = await page.evaluate(PROBE_JS)
            # crop the captcha widget for a compact dataset image
            if probe.get("px"):
                try:
                    from PIL import Image

                    pxb = probe["px"]
                    x0 = max(0, int(pxb["x"]) - 20)
                    y0 = max(0, int(pxb["y"]) - 90)
                    x1 = int(pxb["x"] + pxb["w"]) + 20
                    y1 = int(pxb["y"] + pxb["h"]) + 40
                    im = Image.open(shot)
                    im.crop((x0, y0, min(im.width, x1), min(im.height, y1))).save(frames_dir / f"crop_{shot.stem}.png")
                    probe["crop"] = f"crop_{shot.stem}.png"
                except Exception as e:
                    events.write(json.dumps({"kind": "crop_err", "err": str(e)[:120]}) + "\n")
            frames = []
            for f in page.frames:
                try:
                    info = await f.evaluate(FRAME_JS)
                    if info["text"].strip() or info["btns"]:
                        frames.append({"url": f.url[:100], **info})
                except Exception:
                    pass
            probe["frames"] = frames
            probe["cookie_len"] = len(cookie) if cookie else 0
            meta["frames"].append({"file": shot.name, **probe})
            events.write(json.dumps({"kind": "frame", "file": shot.name, "t": probe["t"], "cookie_len": probe["cookie_len"], "px": probe.get("px"), "frames": frames}, ensure_ascii=False) + "\n")
            print(f"[{i:04d}] cookie={probe['cookie_len']} px={bool(probe.get('px'))} btns={sum(len(f['btns']) for f in frames)}", flush=True)
            if cookie or (args.stop_on_cookie and i > 3 and not probe.get("px")):
                break

        meta["cookie_len"] = len(cookie) if cookie else 0
        meta["ended"] = time.time()
        (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        if cookie and args.cookie_out:
            Path(args.cookie_out).write_text(cookie, encoding="utf-8")
            print("cookie saved", args.cookie_out)
        await browser.close()

    try:
        proc.kill()
    except Exception:
        pass
    events.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--chrome", default=DEFAULT_CHROME)
    ap.add_argument("--proxy", default="18001", help="local xray HTTP proxy port")
    ap.add_argument("--cdp-port", type=int, default=9370)
    ap.add_argument("--duration", type=float, default=90.0)
    ap.add_argument("--interval", type=float, default=0.5)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=950)
    ap.add_argument("--cookie-out", default="")
    ap.add_argument("--stop-on-cookie", action="store_true")
    args = ap.parse_args()
    return asyncio.run(collect(args))


if __name__ == "__main__":
    sys.exit(main())
