"""
collect_api_bulk.py -- fast API-path captcha challenge harvester.

For each attempt:
  1. POST auth.roblox.com/v2/login with the account credentials (fresh session)
  2. solve proof-of-work (if asked) via apis.roblox.com/proof-of-work-service
  3. POST challenge/v1/continue
  4. if the result is captchav2 / PX, POST apis.roblox.com/v2/captcha {challenge_id}
     to obtain the PerimeterX block JSON (blockScript, uuid, vid, ...)
  5. save everything to <out>/samples/<ts>_<port>.json

This is the "API as much as possible" path: no browser, ~3-6s per sample,
different exit IP per xray port. Screenshots still need a browser (see
collect_roblox_login.py); the JSON metadata is useful for training
challenge-type / timing detectors and for building a browser renderer.

Usage:
  python collector/collect_api_bulk.py --accounts accounts.txt --rounds 3 \
      --ports 18001-18020 --out data/api_samples
  accounts.txt lines: user:password
"""
from __future__ import annotations

import argparse
import base64
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/138.0.0.0 Safari/537.36"


def solve_pow(n: int, a: int, t: int) -> str:
    x = a % n
    for _ in range(t):
        x = (x * x) % n
    return str(x)


def parse_ports(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return out


def parse_accounts(path: str) -> list[tuple[str, str]]:
    res = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        u, p = line.split(":", 1)
        res.append((u.strip(), p.strip()))
    return res


def attempt(user: str, pw: str, port: int | None, out_dir: Path, timeout: float) -> dict:
    proxy = f"http://127.0.0.1:{port}" if port else None
    s = requests.Session()
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
    s.headers.update({
        "User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json",
        "Origin": "https://www.roblox.com", "Referer": "https://www.roblox.com/",
    })
    t0 = time.time()
    rec: dict = {"user": user, "port": port, "ts": t0, "steps": []}
    body = {"ctype": "username", "cvalue": user, "password": pw}
    try:
        r = s.post("https://auth.roblox.com/v2/login", json=body, timeout=timeout)
        rec["steps"].append({"s": "csrf", "status": r.status_code, "text": r.text[:120]})
        s.headers["X-CSRF-Token"] = r.headers.get("x-csrf-token", "")
        r = s.post("https://auth.roblox.com/v2/login", json=body, timeout=timeout)
        rec["steps"].append({"s": "login1", "status": r.status_code, "challenge": r.headers.get("rblx-challenge-type"), "text": r.text[:160]})
        if r.status_code == 200:
            ck = s.cookies.get(".ROBLOSECURITY")
            rec["cookie_len"] = len(ck or "")
            rec["steps"].append({"s": "login_ok", "cookie_len": rec["cookie_len"]})
        elif r.headers.get("rblx-challenge-type") == "proofofwork":
            cid = r.headers.get("rblx-challenge-id")
            meta = json.loads(base64.b64decode(r.headers["rblx-challenge-metadata"]))
            sid = meta["sessionId"]
            gid = meta["sharedParameters"]["genericChallengeId"]
            pr = s.get("https://apis.roblox.com/proof-of-work-service/v1/pow-puzzle", params={"sessionID": sid}, timeout=timeout)
            art = pr.json()["artifacts"]
            art = json.loads(art) if isinstance(art, str) else art
            sol = solve_pow(int(art["N"]), int(art["A"]), int(art["T"]))
            vr = s.post("https://apis.roblox.com/proof-of-work-service/v1/pow-puzzle", json={"sessionID": sid, "solution": sol}, timeout=timeout).json()
            cm = json.dumps({"redemptionToken": vr["redemptionToken"], "sessionId": sid})
            cr = s.post("https://apis.roblox.com/challenge/v1/continue", json={"challengeId": gid, "challengeType": "proofofwork", "challengeMetadata": cm}, timeout=timeout)
            cj = cr.json()
            ct = cj.get("challengeType")
            rec["steps"].append({"s": "continue", "status": cr.status_code, "challenge": ct, "pow_ok": vr.get("answerCorrect")})
            rec["challenge_type"] = ct
            rec["challenge_meta"] = cj.get("challengeMetadata")
            if ct:
                md = json.loads(cj["challengeMetadata"])
                ch_id = md.get("challengeId")
                px = s.post("https://apis.roblox.com/v2/captcha", json={"challenge_id": ch_id}, timeout=timeout)
                rec["steps"].append({"s": "v2_captcha", "status": px.status_code, "text": px.text[:300]})
                try:
                    rec["px_block"] = px.json()
                except Exception:
                    rec["px_block_raw"] = px.text[:2000]
                rec["px_uuid"] = (rec.get("px_block") or {}).get("uuid")
                rec["px_vid"] = (rec.get("px_block") or {}).get("vid")
                rec["px_script"] = (rec.get("px_block") or {}).get("blockScript")
            else:
                s.headers.update({
                    "rblx-challenge-id": cid, "rblx-challenge-type": "proofofwork",
                    "rblx-challenge-metadata": base64.b64encode(cm.encode()).decode(),
                })
                r2 = s.post("https://auth.roblox.com/v2/login", json=body, timeout=timeout)
                rec["steps"].append({"s": "login_final", "status": r2.status_code, "text": r2.text[:160]})
                rec["cookie_len"] = len(s.cookies.get(".ROBLOSECURITY") or "")
    except Exception as e:
        rec["error"] = str(e)[:200]
    rec["elapsed"] = round(time.time() - t0, 2)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{int(t0*1000)}_{port or 'direct'}_{user}.json"
    (out_dir / name).write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--accounts", required=True, help="user:password per line")
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--ports", default="18001-18020", help="comma/range e.g. 18001-18020")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default="data/api_samples")
    ap.add_argument("--timeout", type=float, default=25.0)
    ap.add_argument("--delay", type=float, default=1.0)
    args = ap.parse_args()
    accounts = parse_accounts(args.accounts)
    ports = parse_ports(args.ports)
    if not accounts:
        print("no accounts")
        return 1
    out = Path(args.out)
    jobs = []
    for rnd in range(args.rounds):
        for i, (u, p) in enumerate(accounts):
            for j, port in enumerate(ports):
                if (i + j + rnd) % 2 == 0:  # spread across accounts/ports
                    jobs.append((u, p, port))
    random.shuffle(jobs)
    print(f"jobs={len(jobs)} accounts={len(accounts)} ports={len(ports)} out={out}", flush=True)
    ok = err = 0
    with ThreadPoolExecutor(args.workers) as ex:
        futs = []
        for u, p, port in jobs:
            futs.append(ex.submit(attempt, u, p, port, out, args.timeout))
            time.sleep(args.delay / max(1, args.workers))
        for f in futs:
            try:
                rec = f.result()
                if rec.get("error"):
                    err += 1
                else:
                    ok += 1
                print(f"  {rec['user']} port={rec['port']} ct={rec.get('challenge_type')} cookie={rec.get('cookie_len', 0)} err={rec.get('error', '')[:60]}", flush=True)
            except Exception as e:
                err += 1
                print("  worker err", str(e)[:100], flush=True)
    print(f"done ok={ok} err={err} samples={len(list(out.glob('*.json')))}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
