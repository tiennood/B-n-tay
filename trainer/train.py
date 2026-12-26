"""
train.py -- baseline frame classifier for the collected captcha frames.

Predicts `phase` (0..4) from a screenshot. This is the first rung: it tells you
whether the challenge is visible / solved, not how to solve Arkose puzzles yet.
Replace `model.py` with a task-specific head once labels for the puzzle types
(pick-the-X boxes, hold, rotate) are collected.

Usage:
    python trainer/train.py --data data/labeled --epochs 5 --out models/baseline.pt
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset


class _Frames(Dataset):
    def __init__(self, rows, root: Path, size: int = 224):
        self.rows = rows
        self.root = root
        self.size = size

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        r = self.rows[i]
        img = Image.open(self.root / "frames" / r["frame"]).convert("RGB").resize((self.size, self.size))
        x = torch.tensor(list(img.getdata()), dtype=torch.float32).reshape(self.size, self.size, 3).permute(2, 0, 1) / 255.0
        return x, int(r["phase"])


class SmallCNN(nn.Module):
    def __init__(self, n_classes: int = 5):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(3, 16, 3, 2, 1), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(16, 32, 3, 2, 1), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(32, 64, 3, 2, 1), nn.ReLU(), nn.AdaptiveAvgPool2d(1),
            nn.Flatten(), nn.Linear(64, n_classes),
        )

    def forward(self, x):
        return self.net(x)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--epochs", type=int, default=5)
    ap.add_argument("--out", default="models/baseline.pt")
    ap.add_argument("--lr", type=float, default=1e-3)
    args = ap.parse_args()
    root = Path(args.data)
    rows = [r for r in csv.DictReader((root / "labels.csv").open(encoding="utf-8"))]
    rows = [r for r in rows if r.get("phase", "").isdigit()]
    if not rows:
        print("no labeled rows")
        return 1
    split = max(1, int(len(rows) * 0.8))
    train_rows, val_rows = rows[:split], rows[split:] or rows[:1]
    ds = _Frames(train_rows, root)
    dl = DataLoader(ds, batch_size=16, shuffle=True, num_workers=0)
    val_dl = DataLoader(_Frames(val_rows, root), batch_size=16)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = SmallCNN().to(device)
    opt = torch.optim.Adam(model.parameters(), lr=args.lr)
    lossf = nn.CrossEntropyLoss()
    for ep in range(args.epochs):
        model.train()
        tot = 0.0
        for x, y in dl:
            x, y = x.to(device), y.to(device)
            opt.zero_grad()
            loss = lossf(model(x), y)
            loss.backward()
            opt.step()
            tot += loss.item() * len(x)
        model.eval()
        ok = n = 0
        with torch.no_grad():
            for x, y in val_dl:
                x, y = x.to(device), y.to(device)
                p = model(x).argmax(1)
                ok += int((p == y).sum())
                n += len(x)
        print(f"epoch {ep+1}: loss={tot/len(ds):.3f} val_acc={ok/max(1,n):.2f}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    torch.save({"state_dict": model.state_dict(), "size": 224}, args.out)
    print("saved", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
