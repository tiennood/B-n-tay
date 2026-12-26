# Bàn Tay — captcha dataset collector + trainer

Self-hosted pipeline to **collect, label and train** a solver for the interactive
captcha challenges that Roblox login currently serves (`captchav2` / PerimeterX
hold-to-verify). No paid captcha API required; you provide the clicks, the
pipeline provides the data and model.

> Honest limits (read first)
> - `captchav2` is Arkose FunCaptcha (animated puzzles: pick-the-X, rotate, spiral,
>   hand-drawn, hold). PerimeterX is a behavioural hold challenge. Neither is a
>   static text captcha; a model only learns what is in the collected labels.
> - **You still need labels.** `dataset/label.py` is the manual labeler: play the
>   challenge once, the collector records every frame + network/DOM event, the
>   labeler marks which frame shows which phase (start / progress / solved / fail)
>   and the correct click coords (normalized 0-1000).
> - The 2 new Roblox accounts (2026-04-13) are flagged into `captchav2`; old
>   accounts (e.g. SwiftSolar9g5y) pass proof-of-work only -> no captcha data.
>   Use the flagged accounts (or a fresh one) as collector accounts.

## Layout

```
collector/
  collect_roblox_login.py   # Playwright: drive roblox.com/login through xray proxy,
                            # submit username/password, record captcha frames + DOM + net
  collect_api_challenge.py  # requests: PoW flow -> captchav2 metadata dump (for API path)
  frame_extract.py          # ffmpeg-free frame grabber (PIL) for recorded webm/screens
dataset/
  label.py                  # manual labeler (Tk) -> labels.csv
  split.py                  # train/val split + stats
  schema.md                 # labels.csv columns
trainer/
  model.py                  # tiny CNN baseline (PyTorch) for hold-button / phase classification
  train.py                  # train loop, CPU ok / CUDA if available
  export_onnx.py            # optional ONNX export
inference/
  serve.py                  # load model + decide hold duration/click (scaffold)
docs/
  LOCAL_SETUP.md            # proxies (xray-proxy-stream), Chrome path, how to run
```

## Quick start

```powershell
# 0) xray-proxy-stream must be running (20 local HTTP proxies 18001..18020)
#    see C:\Users\Tein\Downloads\xray-proxy-stream

# 1) collect one session per account (frames + json)
python collector/collect_roblox_login.py --user Grac3_Wolf201492 --password 'Generated$2347586' --out data/raw/grac3

# 2) label frames manually (Tk GUI)
python dataset/label.py --raw data/raw/grac3

# 3) split + train
python dataset/split.py --raw data/raw --out data/labeled
python trainer/train.py --data data/labeled --epochs 5 --out models/baseline.pt
```

## Notes

- `collector/collect_roblox_login.py` uses headed Chrome for Testing (the same
  binary RAM's PuppeteerSharp uses, `%LOCALAPPDATA%\PuppeteerSharp\Chrome\...`)
  launched with `--proxy-server=http://127.0.0.1:<xray port>`.
- Captcha widget DOM may render an empty `#px-captcha` iframe on some exits;
  the collector still records the page screenshot + all `about:blank` iframe
  innerText and computed styles, which is exactly what you need to debug/learn.
- Do not commit `data/` or `models/` (see `.gitignore`); only scripts and docs.
