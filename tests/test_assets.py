import sys
from pathlib import Path
import unittest
import wave
from collections import Counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from station_common import ROOT, inventory, make_schedule, LEVELS, TONE_CODES


class AssetTests(unittest.TestCase):
    def test_wav_formats_and_duration(self):
        self.assertEqual(sorted(inventory()["audio"]), ["70", "75", "80", "85", "90"])
        for path in inventory()["audio"].values():
            with wave.open(str(ROOT / "web" / path.lstrip("/"))) as w:
                self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()),
                                 (1, 3, 48000, 48000))

    def test_balanced_design_uses_images_without_replacement(self):
        for count in (15, 75):
            schedule = make_schedule(count, 42)
            self.assertEqual(len(schedule), count)
            self.assertEqual(len({row["image_id"] for row in schedule}), count)
            cells = Counter((row["valence"], row["level_label"]) for row in schedule)
            self.assertEqual(len(cells), 15)
            self.assertEqual(set(cells.values()), {count // 15})
            self.assertEqual({row["tone_code"] for row in schedule}, set(range(4, 9)))
            # Codes must fit the DSI-7's four trigger bits; the tone code names the level.
            self.assertTrue(all(TONE_CODES[row["level_label"]] == row["tone_code"] <= 15 for row in schedule))
        self.assertEqual(TONE_CODES, dict(zip(LEVELS, range(4, 9))))
        with self.assertRaises(ValueError):
            make_schedule(72, 42)  # the retired two-level design

    def test_full_schedule_constraints_across_seeds(self):
        assets = inventory()
        all_ids = {image["image_id"] for image in assets["images"]}
        with patch("station_common.inventory", return_value=assets):
            for seed in range(200):
                rows = make_schedule(75, seed)
                self.assertEqual({row["image_id"] for row in rows}, all_ids)
                self.assertEqual(len(rows), 75)
                cells = Counter((r["valence"], r["level_label"]) for r in rows)
                self.assertEqual(len(cells), 15)
                self.assertEqual(set(cells.values()), {5})
                levels = [row["level_label"] for row in rows]
                self.assertEqual(set(Counter(levels).values()), {15})
                self.assertTrue(all(len(set(levels[i:i+3])) > 1 for i in range(73)))
            self.assertEqual(make_schedule(75, 42), make_schedule(75, 42))

    def test_jittered_timing_is_bounded_reproducible_and_varied(self):
        from station_common import SOA_RANGE_S, ITI_RANGE_S, trial_timing
        rows = make_schedule(75, 7)
        soas = [row["soa_s"] for row in rows]
        self.assertTrue(all(SOA_RANGE_S[0] <= v <= SOA_RANGE_S[1] for v in soas))
        self.assertTrue(all(ITI_RANGE_S[0] <= row["iti_s"] <= ITI_RANGE_S[1] for row in rows))
        self.assertGreater(len(set(soas)), 60)
        self.assertGreater(max(soas) - min(soas), 0.8)
        self.assertEqual(trial_timing(75, 7), trial_timing(75, 7))
        self.assertNotEqual(trial_timing(75, 7), trial_timing(75, 8))


    def test_rest_breaks_after_trials_25_and_50_only(self):
        from station_common import break_after, MAIN_TRIALS, ENGINEERING_TRIALS
        self.assertEqual([t for t in range(1, MAIN_TRIALS + 1) if break_after(t, MAIN_TRIALS)], [25, 50])
        self.assertEqual([t for t in range(1, ENGINEERING_TRIALS + 1) if break_after(t, ENGINEERING_TRIALS)], [])

if __name__ == "__main__":
    unittest.main()
