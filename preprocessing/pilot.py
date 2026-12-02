"""
Description:
    TEMPORARY pilot settings, while the only 5-level recordings are short pilot runs.

    The pilot run (psychopy_pilot.py's 15-trial check) plays each level 3 times, which is below
    grand_average.MIN_EPOCHS (10). With the normal settings every per-level grand average would be
    empty. This file builds the dashboard with a lower minimum instead, without changing
    pipeline.py, grand_average.py or make_dashboard.py.

    Run AFTER pipeline.py, from preprocessing/ with the venv active, instead of make_dashboard.py:
        python pilot.py

    The station's Refresh button uses this file automatically while it exists.
    DELETE THIS FILE once full recordings exist (75 trials, 15 per level): Refresh then goes back to
    make_dashboard.py and the normal minimum of 10 clean epochs per level.

    Results built this way are for checking that the pipeline and graphs work. Levels with 1-3 trials
    are far too noisy to interpret.
"""

import grand_average as ga
import make_dashboard

PILOT_MIN_EPOCHS = 1 #a participant's level counts if it has at least this many clean epochs (normally 10)

if __name__ == "__main__":
    print(f"Pilot settings: a level needs {PILOT_MIN_EPOCHS}+ clean epochs (normally {ga.MIN_EPOCHS}). "
          "Delete pilot.py once full recordings exist.\n")
    ga.MIN_EPOCHS = PILOT_MIN_EPOCHS
    make_dashboard.main()
