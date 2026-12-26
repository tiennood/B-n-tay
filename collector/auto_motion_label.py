"""
auto_motion_label.py -- autonomously generate mouse motion on the Roblox captcha
and auto-label every captured frame from the action log (no human clicking).

Flow:
  1. launch real Chrome for Testing through an xray HTTP proxy, open roblox.com/login
  2. submit username/password of a flagged account -> PerimeterX hold challenge
  3. loop: random human-like motion (bezier move, hover, press-hold 1.2-7s,
     release, click, small drag) around the #px-captcha widget, capturing a PNG
     every --frame-interval seconds
  4. write labels.csv on the fly:
       phase 1 idle      : captcha widget visible, no button down
       phase 2 holding   : mouse button currently down on widget
       phase 3 solved    : .ROBLOSECURITY cookie appeared
       phase 4 failed    : "Please try again" / "try again" in page text
     action hold / click / none + normalized 0-1000 x,y of the pointer
     hold_ms = duration of the current/last hold
  5. also dump event JSON lines for debugging

Usage:
  python collector/auto_motion_label.py --user BlazeWolfMystic2017 --password '...' \
      --proxy 18003 --out data/raw/auto_blaze_18003 --duration 120
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

DEFAULT_CHROME = os.path.join(
    os.environ.get("LOCALAPPDATA", ""),
    r"PuppeteerSharp\Chrome\Win64-124.0.6367.201\chrome-win64\chrome.exe",
)

PROBE = r"""
() => {
  const out = {url: location.href, px: null, text: '', cookieHint: ''};
  try {
    const e = document.querySelector('#px-captcha');
    if (e) { const r = e.getBoundingClientRect(); if (r.width > 5) out.px = {x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height)}; }
  } catch (err) {}
  try {
    out.text = (document.body.innerText || '').slice(-800);
    if (!out.px) {
      const txt = out.text.toLowerCase();
      const hold = txt.includes("hold the button") || txt.includes("press and hold") || txt.includes("giữ nút") || txt.includes("nhấn giữ") || txt.includes("verify you're human") || txt.includes("xác minh bạn");
      if (hold) out.px = {x: 300, y: 350, w: 310, h: 42, fallback: true};
    }
  } catch (err) {}
  return out;
}
"""


def bezier(p0, p1, p2, p3, n=30):
    pts = []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t ** 2 * p2[0] + t ** 3 * p3[0]
        y = (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t ** 2 * p2[1] + t ** 3 * p3[1]
        pts.append((round(x), round(y)))
    return pts


async def run(args: argparse.Namespace) -> int:
    out = Path(args.out)
    frames = out / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    labels_path = out / "labels.csv"
    labels = labels_path.open("w", encoding="utf-8", newline="")
    w = csv.DictWriter(labels, fieldnames=["frame", "phase", "action", "x", "y", "hold_ms", "note"])
    w.writeheader()
    events = (out / "events.jsonl").open("w", encoding="utf-8")

    prof = out / "profile"
    proc = subprocess.Popen(
        [
            args.chrome, f"--remote-debugging-port={args.cdp_port}", "--user-data-dir=" + str(prof),
            "--no-first-run", "--no-default-browser-check", "--disable-blink-features=AutomationControlled",
            f"--proxy-server=http://127.0.0.1:{args.proxy}", f"--window-size={args.width},{args.height}",
            "--lang=en-US", "https://www.roblox.com/login",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    await asyncio.sleep(7)
    rng = random.Random(args.seed)
    n_rows = 0
    solved = False
    try:
        async with async_playwright() as ap:
            browser = await ap.chromium.connect_over_cdp(f"http://127.0.0.1:{args.cdp_port}", timeout=15000)
            ctx = browser.contexts[0]
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await page.wait_for_selector("#login-username", timeout=30000)
            await page.wait_for_timeout(1200)
            await page.fill("#login-username", args.user)
            await page.fill("#login-password", args.password)
            await page.wait_for_timeout(300)
            await page.press("#login-password", "Enter")
            await page.wait_for_timeout(1000)

            vw, vh = args.width, args.height
            cur = [vw // 2, vh // 2]
            held_ms = 0
            action = "none"
            down_at = 0.0

            async def cookie_len():
                ck = [c for c in await ctx.cookies("https://www.roblox.com") if c["name"] == ".ROBLOSECURITY"]
                return len(ck[0]["value"]) if ck else 0

            t_end = time.time() + args.duration
            idx = 0
            while time.time() < t_end and not solved:
                # probe widget box
                pr = await page.evaluate(PROBE)
                px = pr.get("px")
                text = pr.get("text") or ""
                ck = await cookie_len()
                if ck > 50:
                    solved = True
                phase = 3 if solved else (2 if action == "hold" else (4 if "try again" in text.lower() else (1 if px else 0)))
                idx += 1
                name = f"f_{idx:05d}.png"
                shot_ok = False
                try:
                    await page.screenshot(path=str(frames / name))
                    shot_ok = True
                except Exception:
                    pass
                if shot_ok:
                    w.writerow({
                        "frame": name, "phase": phase, "action": action,
                        "x": max(0, min(1000, round(cur[0] / vw * 1000))),
                        "y": max(0, min(1000, round(cur[1] / vh * 1000))),
                        "hold_ms": held_ms, "note": "auto",
                    })
                    n_rows += 1
                events.write(json.dumps({"t": time.time(), "idx": idx, "phase": phase, "action": action, "px": px, "cookie": ck, "text": text[-180:]})+ "\n")

                if solved:
                    break

                # choose a motion primitive
                if px:
                    cx = px["x"] + px["w"] / 2 + rng.randint(-px["w"] // 3, px["w"] // 3)
                    cy = px["y"] + px["h"] / 2 + rng.randint(-px["h"] // 3, px["h"] // 3)
                else:
                    cx = rng.randint(vw // 4, vw * 3 // 4)
                    cy = rng.randint(vh // 4, vh * 2 // 3)
                p0 = (cur[0], cur[1])
                p1 = (cur[0] + rng.randint(-160, 160), cur[1] + rng.randint(-120, 120))
                p2 = (cx + rng.randint(-80, 80), cy + rng.randint(-60, 60))
                p3 = (cx, cy)
                for (mx, my) in bezier(p0, p1, p2, p3, rng.randint(18, 34)):
                    await page.mouse.move(max(0, min(vw - 1, mx)), max(0, min(vh - 1, my)))
                    cur[0], cur[1] = max(0, min(vw - 1, mx)), max(0, min(vh - 1, my))
                    await asyncio.sleep(rng.uniform(0.004, 0.014))

                if px or rng.random() < 0.3:
                    # hover a bit
                    await asyncio.sleep(rng.uniform(0.3, 1.2))
                    # press & hold
                    action = "hold"
                    down_at = time.time()
                    await page.mouse.move(cx, cy)
                    cur[0], cur[1] = cx, cy
                    await page.mouse.down()
                    hold_target = rng.uniform(args.hold_min, args.hold_max)
                    while time.time() - down_at < hold_target and not solved:
                        pr2 = await page.evaluate(PROBE)
                        text2 = pr2.get("text") or ""
                        ck2 = await cookie_len()
                        if ck2 > 50:
                            solved = True
                        idx += 1
                        held_ms = int((time.time() - down_at) * 1000)
                        phase2 = 3 if solved else (4 if "try again" in text2.lower() else 2)
                        name2 = f"f_{idx:05d}.png"
                        try:
                            await page.screenshot(path=str(frames / name2))
                            w.writerow({"frame": name2, "phase": phase2, "action": "hold",
                                        "x": max(0, min(1000, round(cur[0] / vw * 1000))),
                                        "y": max(0, min(1000, round(cur[1] / vh * 1000))),
                                        "hold_ms": held_ms, "note": "auto-hold"})
                            n_rows += 1
                        except Exception:
                            pass
                        events.write(json.dumps({"t": time.time(), "idx": idx, "phase": phase2, "action": "hold", "held_ms": held_ms, "px": pr2.get("px"), "cookie": ck2, "text": text2[-180:]}) + "\n")
                        await asyncio.sleep(args.frame_interval)
                    await page.mouse.up()
                    held_ms = int((time.time() - down_at) * 1000)
                    action = "hold"
                    # check whether the challenge is still present; if a random click
                    # opened another modal (one-time code / quick sign-in) or the hold
                    # dismissed it, retry the login submit to bring the captcha back
                    await asyncio.sleep(0.4)
                    pr_after = await page.evaluate(PROBE)
                    txt_after = (pr_after.get("text") or "").lower()
                    still = ("hold the button" in txt_after) or ("press and hold" in txt_after) or ("verify you" in txt_after) or ("giữ nút" in txt_after) or ("xác minh" in txt_after)
                    if not still and not solved:
                        try:
                            await page.keyboard.press("Escape")
                            await page.wait_for_timeout(500)
                            await page.fill("#login-username", args.user)
                            await page.fill("#login-password", args.password)
                            await page.press("#login-password", "Enter")
                            await page.wait_for_timeout(2500)
                        except Exception:
                            pass
                else:
                    action = "click" if rng.random() < 0.5 else "none"
                    await asyncio.sleep(rng.uniform(0.4, 1.4))
                print(f"[{idx}] phase={phase} action={action} px={bool(px)} cookie={ck} rows={n_rows} solved={solved}", flush=True)
                await asyncio.sleep(rng.uniform(0.1, 0.4))
            await browser.close()
    except Exception as exc:
        print("ERR", str(exc)[:200], flush=True)
    finally:
        try:
            proc.kill()
        except Exception:
            pass
        labels.close()
        events.close()
    print(f"done rows={n_rows} solved={solved} labels={labels_path}", flush=True)
    return 0 if n_rows else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--chrome", default=DEFAULT_CHROME)
    ap.add_argument("--proxy", default="18001")
    ap.add_argument("--cdp-port", type=int, default=9380)
    ap.add_argument("--duration", type=float, default=90.0)
    ap.add_argument("--frame-interval", type=float, default=0.45, help="seconds between frames during hold")
    ap.add_argument("--hold-min", type=float, default=1.2)
    ap.add_argument("--hold-max", type=float, default=5.0)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=950)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
