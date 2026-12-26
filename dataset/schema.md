# Labels schema

`labels.csv` (one row per collected frame):

| column | meaning |
|---|---|
| `frame` | PNG filename in `frames/` |
| `phase` | 0=no captcha, 1=captcha idle, 2=holding/progress, 3=solved, 4=failed |
| `action` | `none`, `hold`, `click` |
| `x`,`y` | click point, normalized 0–1000 |
| `hold_ms` | hold duration in milliseconds (for press-and-hold challenges) |
| `note` | free text |
| `run` | collector run name (added by `split.py`) |

For Arkose `captchav2` puzzles add a `puzzle_type` column (`pick_the`,
`rotate`, `spiral`, `hand`, …) and a `box` column (`[x1,y1,x2,y2]` normalized
0–1000) when labeling images; the baseline CNN only predicts `phase`, a
task-specific head is the next step once data exists.
