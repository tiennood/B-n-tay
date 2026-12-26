"""
label.py -- manual labeler for collected captcha frames.

Reads <raw>/events.jsonl + <raw>/frames/*.png, shows frames one by one with Tk,
lets you assign:
    phase   : 0=no captcha, 1=captcha shown (idle), 2=holding/progress, 3=solved, 4=failed
    action  : none | hold | click
    point   : click point in normalized 0-1000 coords (clicked on image)
    hold_ms : how long the button was held (ms), for the hold challenge
Writes <raw>/labels.csv  (columns: frame,phase,action,x,y,hold_ms,note)

Usage: python dataset/label.py --raw data/raw/grac3
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

try:
    import tkinter as tk

    from PIL import Image, ImageTk
except Exception as exc:  # pragma: no cover
    raise SystemExit(f"tkinter/PIL required: {exc}")

FIELDS = ["frame", "phase", "action", "x", "y", "hold_ms", "note"]
PHASES = {0: "none", 1: "idle", 2: "holding", 3: "solved", 4: "failed"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    raw = Path(args.raw)
    frames = sorted((raw / "frames").glob("*.png"))
    crops = [p for p in frames if p.name.startswith("crop_")]
    if crops:
        frames = crops
    if not frames:
        raise SystemExit("no frames in " + str(raw / "frames"))
    out_csv = Path(args.out) if args.out else raw / "labels.csv"
    existing = {}
    if out_csv.exists():
        for row in csv.DictReader(out_csv.open(encoding="utf-8")):
            existing[row["frame"]] = row

    root = tk.Tk()
    root.title("label -- phase 0-4 / action none hold click / Enter next")
    state = {"i": 0, "phase": 1, "action": "none", "x": 500, "y": 500, "hold_ms": 0, "note": ""}

    canvas = tk.Canvas(root, width=960, height=720, bg="black")
    canvas.pack()
    info = tk.StringVar()
    tk.Label(root, textvariable=info, font=("Consolas", 11)).pack(fill="x")
    status = tk.Label(root, text="", font=("Consolas", 11))
    status.pack(fill="x")

    photo = {"img": None}
    scale = {"sx": 1.0, "sy": 1.0}

    def show():
        f = frames[state["i"]]
        im = Image.open(f)
        im.thumbnail((960, 720))
        scale["sx"] = im.width / Image.open(f).width
        scale["sy"] = im.height / Image.open(f).height
        photo["img"] = ImageTk.PhotoImage(im)
        canvas.delete("all")
        canvas.create_image(0, 0, anchor="nw", image=photo["img"])
        prev = existing.get(f.name, {})
        info.set(f"[{state['i']+1}/{len(frames)}] {f.name}  prev={prev.get('phase','-')} {prev.get('action','-')}  phase={state['phase']} action={state['action']} x={state['x']} y={state['y']} hold={state['hold_ms']}")

    def save_and_next():
        f = frames[state["i"]]
        existing[f.name] = {"frame": f.name, "phase": str(state["phase"]), "action": state["action"], "x": str(state["x"]), "y": str(state["y"]), "hold_ms": str(state["hold_ms"]), "note": state["note"]}
        with out_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            for k in sorted(existing):
                w.writerow({kk: existing[k].get(kk, "") for kk in FIELDS})
        state["i"] += 1
        if state["i"] >= len(frames):
            root.destroy()
            return
        show()

    def on_key(e):
        k = e.keysym
        if k in "01234":
            state["phase"] = int(k)
        elif k == "n":
            state["action"] = "none"
        elif k == "h":
            state["action"] = "hold"
        elif k == "c":
            state["action"] = "click"
        elif k == "Return":
            save_and_next()
            return
        elif k == "BackSpace":
            state["i"] = max(0, state["i"] - 1)
        elif k == "+":
            state["hold_ms"] += 250
        elif k == "-":
            state["hold_ms"] = max(0, state["hold_ms"] - 250)
        show()

    def on_click(e):
        f = Image.open(frames[state["i"]])
        imgw = max(1, photo["img"].width())
        imgh = max(1, photo["img"].height())
        state["x"] = max(0, min(1000, round(e.x / imgw * 1000)))
        state["y"] = max(0, min(1000, round(e.y / imgh * 1000)))
        state["action"] = "click"
        show()

    root.bind("<Key>", on_key)
    canvas.bind("<Button-1>", on_click)
    show()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
