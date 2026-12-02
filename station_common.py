"""Portable stimulus inventory and pilot schedule; no hardware access on import."""
from pathlib import Path
import json
import random
import hashlib

ROOT = Path(__file__).resolve().parent
CATEGORIES = ("pleasant", "neutral", "unpleasant")
LEVELS = ("70", "75", "80", "85", "90")
IMAGES_PER_CATEGORY = 25  # 5 per level
MAIN_TRIALS = len(CATEGORIES) * IMAGES_PER_CATEGORY  # 75
ENGINEERING_TRIALS = len(CATEGORIES) * len(LEVELS)  # 15: each category x level cell once
IMAGE_CODES = {"pleasant": 1, "neutral": 2, "unpleasant": 3}
# The DSI-7 records four trigger bits (codes 0-15), too few for one code per
# category x level cell. The tone code carries the level only; the category is the
# image code sent just before it in the same trial.
TONE_CODES = {level: 4 + index for index, level in enumerate(LEVELS)}  # 4-8
# Image-onset-to-tone-onset interval (SOA), drawn uniformly per trial so the tone
# cannot be anticipated, and so picture-evoked activity is not time-locked to it.
SOA_RANGE_S = (1.0, 2.0)
# Fixation after the rating response, before the fixed 1 s pre-image fixation.
ITI_RANGE_S = (0.5, 1.5)
# Rest breaks: after every 25th trial except the last (a 75-trial run rests after trials 25 and 50;
# a 15-trial run has none). The break lasts at least BREAK_MIN_S, then the participant presses
# SPACE to continue. Trigger code 9 marks each break's start.
BREAK_EVERY_TRIALS = 25
BREAK_MIN_S = 30
BREAK_CODE = 9


def break_after(trial, total):
    """True if the participant rests after this trial (1-based) of a run of `total` trials."""
    return trial % BREAK_EVERY_TRIALS == 0 and trial < total


def trial_timing(count, seed):
    """Per-trial jittered timings, reproducible from the schedule seed.

    Uses its own random stream, so adding timing leaves the image/level order
    for a given seed unchanged. Values are rounded to the millisecond.
    """
    rng = random.Random() if seed is None else random.Random(f"{seed}-timing")
    return [{"soa_s": round(rng.uniform(*SOA_RANGE_S), 3),
             "iti_s": round(rng.uniform(*ITI_RANGE_S), 3)} for _ in range(count)]


def inventory():
    images = []
    for category in CATEGORIES:
        for path in sorted((ROOT / "web/assets/images" / category).glob("*.jpg")):
            images.append({"image_id": category + "/" + path.stem,
                           "valence": category, "filename": path.name,
                           "path": "/" + path.relative_to(ROOT / "web").as_posix(),
                           "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    counts = {c: sum(item["valence"] == c for item in images) for c in CATEGORIES}
    if any(count != IMAGES_PER_CATEGORY for count in counts.values()):
        raise ValueError("Expected %d images in each of the three categories (web/assets/images/<category>/*.jpg); found %s"
                         % (IMAGES_PER_CATEGORY, ", ".join("%s %d" % item for item in counts.items())))
    return {"version": "supplied-images-1s-v2-5level", "images": images,
            "audio": {level: inventory_audio(level) for level in LEVELS},
            "tone_seconds": 1.0, "acoustic_calibration_verified": False}


def balanced_levels(per_level, rng, levels=LEVELS, max_run=2):
    """Sample an order with per_level of each level and no run longer than max_run.

    Rejection sampling: shuffle the full multiset and retry until no level occurs
    more than max_run times in a row. Every valid order is equally likely. For
    5 levels x 15 trials, roughly 60% of shuffles are accepted.
    """
    order = [level for level in levels for _ in range(per_level)]
    while True:
        rng.shuffle(order)
        if all(len(set(order[i:i + max_run + 1])) > 1 for i in range(len(order) - max_run)):
            return list(order)


def make_schedule(count=MAIN_TRIALS, seed=None):
    if count not in (ENGINEERING_TRIALS, MAIN_TRIALS):
        raise ValueError("Choose %d engineering trials or %d pilot trials" % (ENGINEERING_TRIALS, MAIN_TRIALS))
    rng = random.Random(seed)
    images = inventory()["images"]
    per_cell = count // ENGINEERING_TRIALS  # images per category x level cell
    rows = []
    for category in CATEGORIES:
        pool = [image for image in images if image["valence"] == category]
        rng.shuffle(pool)
        for offset, level in enumerate(LEVELS):
            for image in pool[offset * per_cell:(offset + 1) * per_cell]:
                rows.append({**image, "level_label": level,
                             "audio_file": "web/assets/audio/tone_target_" + level + "dbSPL_1s.wav",
                             "image_code": IMAGE_CODES[category], "tone_code": TONE_CODES[level]})
    pools = {level: [row for row in rows if row["level_label"] == level] for level in LEVELS}
    for pool in pools.values():
        rng.shuffle(pool)
    ordered = [pools[level].pop() for level in balanced_levels(count // len(LEVELS), rng)]
    timing = trial_timing(count, seed)
    return [{"trial": index, **row, **timing[index - 1]} for index, row in enumerate(ordered, 1)]


def browser_schedule(seed):
    return [{"trial": row["trial"], "image_id": row["image_id"],
             "image_source": "supplied_finalized_image_set", "image_path": row["path"],
             "image_sha256": row["sha256"], "valence": row["valence"],
             "level": row["level_label"], "audio_path": inventory_audio(row["level_label"]),
             "gain": 0.1, "soa_s": row["soa_s"]} for row in make_schedule(MAIN_TRIALS, seed)]


def inventory_audio(level):
    return "/assets/audio/tone_target_" + level + "dbSPL_1s.wav"


if __name__ == "__main__":
    (ROOT / "web/assets/manifest.json").write_text(json.dumps(inventory(), indent=2))
    print("Indexed %d supplied images and %d one-second WAV files" % (MAIN_TRIALS, len(LEVELS)))
