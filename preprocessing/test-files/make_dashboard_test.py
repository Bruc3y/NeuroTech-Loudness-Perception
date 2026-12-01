"""Checks that make_dashboard.py builds a complete, consistent dashboard/data.js.

Lives in preprocessing/test-files/. Run AFTER pipeline.py, with the venv active:
    python test-files/check_make_dashboard.py

It runs make_dashboard.py itself, then reads data.js back and checks it.
"""
import json
import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TEST_DIR.parent))

import numpy as np
import pandas as pd

import config as cfg
import make_dashboard

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def note(name, detail=""):
    print(f"[NOTE] {name}" + (f"  ({detail})" if detail else ""))


# ---- 1. Run it
print("Running make_dashboard.py ...\n")
make_dashboard.main()
print("\n----- Checking data.js -----")
path = cfg.DASHBOARD_DIR / "data.js"
check("data.js was written", path.exists(), str(path))
if not path.exists():
    sys.exit(1)

# ---- 2. The file format
text = path.read_text()
prefix = "window.EEG_DATA = "
check("data.js starts with 'window.EEG_DATA = ' and ends with ';'",
      text.startswith(prefix) and text.rstrip().endswith(";"))
try:
    D = json.loads(text[len(prefix):].rstrip().rstrip(";"))
    check("The data part is valid JSON", True)
except json.JSONDecodeError as err:
    check("The data part is valid JSON", False, str(err))
    sys.exit(1)
size_mb = path.stat().st_size / 1e6
check("File size is reasonable (< 50 MB)", size_mb < 50, f"{size_mb:.1f} MB")
if "NaN" in text or "Infinity" in text:
    note("data.js contains NaN/Infinity", "JavaScript reads it, but those values will show as gaps or '–'")

# ---- 3. Top-level structure
keys = {"generated", "settings", "windows", "erp_channels", "overview", "participants"}
check("Has every top-level section", keys <= set(D), f"missing: {sorted(keys - set(D))}" if keys - set(D) else "")
check("N1/P2 windows match config (in ms)",
      D["windows"] == {"N1": [w * 1000 for w in cfg.N1_WINDOW], "P2": [w * 1000 for w in cfg.P2_WINDOW]},
      f"{D['windows']}")

# ---- 4. Participants
jsons = sorted((cfg.OUT_DIR / "dashboard_data").glob("*.json"))
subjects = [p["subject"] for p in D["participants"]]
check("One participant per JSON file in output/dashboard_data", len(subjects) == len(jsons),
      f"{len(subjects)} in data.js, {len(jsons)} files")
check("Participant names are unique", len(set(subjects)) == len(subjects), f"{subjects}")
p_keys = {"subject", "info", "snippet", "spectrum", "blinks", "epochs", "erp", "positions", "peaks"}
bad = [p["subject"] for p in D["participants"] if not p_keys <= set(p)]
check("Every participant has every section", not bad, f"incomplete: {bad}" if bad else "")
for p in D["participants"]:
    n_t = len(p["erp"]["t"])
    lens = {len(v) for c in p["erp"]["conditions"].values() for v in c["data"].values()}
    if lens != {n_t}:
        check(f"{p['subject']}: every ERP has {n_t} time points", False, f"found lengths {lens}")

# ---- 5. Overview
O = D["overview"]
tones = [c for c in cfg.EVENT_ID]
check("Overview has every section",
      {"t", "tones", "groups", "summary", "grand", "pooled_by_participant", "trend", "grand_peaks"} <= set(O))
check("Tones match EVENT_ID (order kept)", O["tones"] == [t for t in tones if t in O["grand"]], f"{O['tones']}")
check("Tone groups match TONE_GROUPS", O["groups"] == {g: m for g, m in cfg.TONE_GROUPS.items() if g in O["grand"]},
      f"{list(O['groups'])}")
levels = {"all_tones", *O["tones"], *O["groups"]}
check("Grand averages exist for all tones pooled, every tone and every group", levels <= set(O["grand"]),
      f"missing: {sorted(levels - set(O['grand']))}" if levels - set(O["grand"]) else f"{len(O['grand'])} levels")
lens = {len(v) for lv in O["grand"].values() for v in lv["data"].values()}
check("Every grand-average ERP has the right number of time points", lens == {len(O["t"])},
      f"{len(O['t'])} expected, found {lens}")
check("Grand-average participant counts are believable",
      all(1 <= lv["n"] <= len(subjects) for lv in O["grand"].values()),
      ", ".join(f"{k}: {v['n']}" for k, v in O["grand"].items()))
check("Pooled ERPs come from known participants", set(O["pooled_by_participant"]) <= set(subjects))
check("Loudness trend has one value per tone",
      all(len(v) == len(O["tones"]) for comp in O["trend"].values() for v in comp.values()))

summary_csv = cfg.OUT_DIR / "run_summary.csv"
if summary_csv.exists():
    files = pd.read_csv(summary_csv, dtype=str).file.tolist()
    check("Recordings table matches run_summary.csv", [r["file"] for r in O["summary"]] == files,
          f"{len(files)} recordings")
    ok_files = [r["file"] for r in O["summary"] if r["status"] == "OK"]
    check("Every OK recording has a participant tab", set(ok_files) <= set(subjects),
          f"missing tabs: {sorted(set(ok_files) - set(subjects))}" if set(ok_files) - set(subjects) else "")
else:
    note("No run_summary.csv", "run pipeline.py so the Recordings table isn't empty")

# ---- 6. The numbers agree with each other
# a) Each participant's pooled ERP in the Overview = the pooled ERP on their own tab
worst = 0.0
for subj, pooled in O["pooled_by_participant"].items():
    own = next(p for p in D["participants"] if p["subject"] == subj)["erp"]["conditions"]["all_tones"]["data"]
    for ch, vals in pooled.items():
        worst = max(worst, float(np.max(np.abs(np.array(vals) - np.array(own[ch])))))
check("Overview pooled ERPs match each participant's own tab", worst < 0.05, f"largest difference {worst:.3f} µV")

# b) The grand average = the mean of the participants' pooled ERPs (recomputed here)
worst = 0.0
for ch, grand_vals in O["grand"]["all_tones"]["data"].items():
    stack = [np.array(d[ch]) for d in O["pooled_by_participant"].values() if ch in d]
    worst = max(worst, float(np.max(np.abs(np.mean(stack, axis=0) - np.array(grand_vals)))))
check("Grand average = mean of participants (recomputed independently)", worst < 0.05,
      f"largest difference {worst:.3f} µV")

# ---- 7. The page files
for name in ("index.html", "style.css", "app.js"):
    if not (cfg.DASHBOARD_DIR / name).exists():
        note(f"dashboard/{name} not created yet", "fine if you haven't reached that step of the guide")
html = cfg.DASHBOARD_DIR / "index.html"
if html.exists():
    h = html.read_text()
    check("index.html loads data.js before app.js",
          "data.js" in h and "app.js" in h and h.index("data.js") < h.index("app.js"))

print(f"\n{sum(results)}/{len(results)} checks passed.")
if len(subjects) == 1:
    note("Only one participant so far", "the 'grand average' is that one person; it fills out as you add recordings")