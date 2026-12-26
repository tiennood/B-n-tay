"""
split.py -- copy labeled frames into data/labeled with a train/val split
and print stats. Also merges labels.csv from several raw collector runs.

Usage: python dataset/split.py --raw data/raw --out data/labeled
"""
from __future__ import annotations

import argparse
import csv
import shutil
from collections import Counter
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True, help="folder with <account>/labels.csv + frames/")
    ap.add_argument("--out", required=True)
    ap.add_argument("--val-frac", type=float, default=0.2)
    args = ap.parse_args()
    raw, out = Path(args.raw), Path(args.out)
    rows = []
    for labels in sorted(raw.glob("*/labels.csv")):
        run = labels.parent.name
        for r in csv.DictReader(labels.open(encoding="utf-8")):
            r["run"] = run
            rows.append(r)
    if not rows:
        print("no labels.csv under", raw)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    (out / "frames").mkdir(exist_ok=True)
    rows.sort(key=lambda r: r["frame"])
    n_val = max(1, int(len(rows) * args.val_frac))
    {id(r) for r in rows[::max(1, len(rows) // n_val)][:n_val]} if rows else set()
    with (out / "labels.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["frame", "phase", "action", "x", "y", "hold_ms", "note", "run"])
        w.writeheader()
        for r in rows:
            src = raw / r["run"] / "frames" / r["frame"]
            if src.exists():
                shutil.copy2(src, out / "frames" / r["frame"])
            w.writerow({k: r.get(k, "") for k in w.fieldnames})
    print("rows", len(rows), "phases", Counter(r.get("phase") for r in rows), "actions", Counter(r.get("action") for r in rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
