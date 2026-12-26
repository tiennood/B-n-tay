# collectors

| script | path | what it saves |
|---|---|---|
| `collect_api_bulk.py` | API only (`requests`), fast | `data/api_samples/*.json`: PoW result, `challenge_type`, `challenge_meta`, PerimeterX `px_block` (appId `PXbf8PROpW`, `uuid`, `vid`, `blockScript`), timing |
| `collect_api_challenge.py` | API only, one account | pretty-printed PoW -> challenge trail |
| `collect_roblox_login.py` | headed Chrome for Testing via xray proxy | `frames/frame_*.png` full page + `crop_*.png` captcha widget, `events.jsonl` (net + DOM + buttons), `meta.json` |

## Measured on 2026-12-26

- 50 API samples (2 accounts x 10 xray ports x 5 rounds): 49 `captchav2` + 1 rate-limited.
  Every `captchav2` resolves to PerimeterX block `PXbf8PROpW` (`captcha.px-cdn.net/PXbf8PROpW/captcha.js`).
- 40s browser run (Blaze, port 18002): 27 widget crops of the hold challenge,
  button rect 310x42, text "Press and hold •••", `#px-captcha` container.

API path cannot yield screenshots: the challenge is rendered client-side by
PerimeterX `captcha.js` after `POST apis.roblox.com/v2/captcha` returns the block.
Screenshots therefore come from the browser collector.
