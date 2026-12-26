"""
collect_api_challenge.py -- dump the Roblox login challenge metadata via the API path.

Runs the proof-of-work login flow (no browser), then prints the challenge that
Roblox returns after proof-of-work: for flagged accounts this is `captchav2`
(Arkose) and its metadata. Useful for collecting challenge IDs / timing data
without a browser.

Usage:
    python collector/collect_api_challenge.py --user Grac3_Wolf201492 --password '...'
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import time

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/138.0.0.0 Safari/537.36"


def solve_pow(n: int, a: int, t: int) -> str:
    x = a % n
    for _ in range(t):
        x = (x * x) % n
    return str(x)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--proxy", default="", help="http://127.0.0.1:18001")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    s = requests.Session()
    if args.proxy:
        s.proxies = {"http": args.proxy, "https": args.proxy}
    s.headers.update({
        "User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json",
        "Origin": "https://www.roblox.com", "Referer": "https://www.roblox.com/",
    })
    trail = []
    t0 = time.time()
    body = {"ctype": "username", "cvalue": args.user, "password": args.password}
    r = s.post("https://auth.roblox.com/v2/login", json=body, timeout=25)
    s.headers["X-CSRF-Token"] = r.headers.get("x-csrf-token", "")
    r = s.post("https://auth.roblox.com/v2/login", json=body, timeout=25)
    if r.headers.get("rblx-challenge-type") != "proofofwork":
        trail.append({"step": "first", "status": r.status_code, "text": r.text[:200]})
    else:
        cid = r.headers.get("rblx-challenge-id")
        meta = json.loads(base64.b64decode(r.headers["rblx-challenge-metadata"]))
        sid = meta["sessionId"]
        gid = meta["sharedParameters"]["genericChallengeId"]
        pr = s.get("https://apis.roblox.com/proof-of-work-service/v1/pow-puzzle", params={"sessionID": sid}, timeout=25)
        art = pr.json()["artifacts"]
        art = json.loads(art) if isinstance(art, str) else art
        sol = solve_pow(int(art["N"]), int(art["A"]), int(art["T"]))
        vr = s.post("https://apis.roblox.com/proof-of-work-service/v1/pow-puzzle", json={"sessionID": sid, "solution": sol}, timeout=25).json()
        cm = json.dumps({"redemptionToken": vr["redemptionToken"], "sessionId": sid})
        cr = s.post("https://apis.roblox.com/challenge/v1/continue", json={"challengeId": gid, "challengeType": "proofofwork", "challengeMetadata": cm}, timeout=25)
        cj = cr.json()
        trail.append({"step": "after_pow", "status": cr.status_code, "challengeType": cj.get("challengeType"), "metadata": cj.get("challengeMetadata")})
        if not cj.get("challengeType"):
            s.headers.update({"rblx-challenge-id": cid, "rblx-challenge-type": "proofofwork", "rblx-challenge-metadata": base64.b64encode(cm.encode()).decode()})
            r2 = s.post("https://auth.roblox.com/v2/login", json=body, timeout=25)
            trail.append({"step": "final", "status": r2.status_code, "cookie_len": len(s.cookies.get(".ROBLOSECURITY") or "")})
    out = {"user": args.user, "elapsed": round(time.time() - t0, 1), "trail": trail}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if args.out:
        open(args.out, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
