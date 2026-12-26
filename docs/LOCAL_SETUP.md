# Local setup

## Proxies (xray-proxy-stream)

Roblox's login HTML/API is blocked on this host's direct IP; the working exit is
the local xray proxy stream:

```
cd C:\Users\Tein\Downloads\xray-proxy-stream
python xray_proxy_stream.py --count 20 --start-port 18001 --check-interval 60
```

Local HTTP proxies: `http://127.0.0.1:18001` … `18020`. Each has a different
exit IP/country (SG/DE/IT/NL/CH/FR/JP). Test an exit with:

```
curl.exe -x http://127.0.0.1:18001 https://www.cloudflare.com/cdn-cgi/trace
```

## Chrome

`collector/collect_roblox_login.py` defaults to the Chrome for Testing binary
used by RAM's PuppeteerSharp:

```
%LOCALAPPDATA%\PuppeteerSharp\Chrome\Win64-124.0.6367.201\chrome-win64\chrome.exe
```

Override with `--chrome <path>`.

## Accounts

- Old accounts (e.g. `SwiftSolar9g5y`) pass proof-of-work only → no captcha data.
- New accounts created 2026-04-13 (`Grac3_Wolf201492`, `BlazeWolfMystic2017`)
  get `captchav2` (Arkose) on the API path and PerimeterX hold on web login →
  use them for collection.

Do not commit cookies, passwords, collected frames or model weights.

## Labeling UI controls

`dataset/label.py`:
- `0..4` phase (none/idle/holding/solved/failed)
- `n` action none, `h` hold, `c` click, click on image sets normalized x/y
- `+` / `-` hold_ms ±250
- `Enter` save & next, `Backspace` previous
