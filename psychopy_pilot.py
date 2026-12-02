"""Run in installed PsychoPy Coder. Real MMBT-S writes; Windows owns EEG recording.

Equipment pilot only. File labels do not establish dB SPL. Default playback gain
is 0.1 (-20 dB); no physical stimulus timing or EEG quality is inferred here.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import csv
import json
import hashlib
import math
import re
import sys
import wave

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from station_common import (make_schedule, inventory, SOA_RANGE_S, ITI_RANGE_S,
                            ENGINEERING_TRIALS, MAIN_TRIALS, BREAK_MIN_S, BREAK_CODE, break_after)

# File naming (see README "File naming"): recordings/sub-<participant>_ses-<NN>_run-<NN>/.
# Keep ID_PATTERN and SESSION_PATTERN in step with PARTICIPANT_PATTERN and SESSION_ID_PATTERN in server.py.
ID_PATTERN = r"[A-Za-z0-9]{1,32}"
SESSION_PATTERN = r"sub-(" + ID_PATTERN + r")_ses-([0-9]{2,3})"
ID_HELP = "use 1-32 letters and numbers only (no spaces, underscores or hyphens), e.g. P001."
# Loudness rating after each tone: 1 = quietest ... 5 = loudest. Runs before December 2026 used 1-7.
# Keep in step with RATING_MAX in web/app.js.
RATING_MIN, RATING_MAX = 1, 5
RATING_KEYS = [str(value) for value in range(RATING_MIN, RATING_MAX + 1)]


def parse_args(argv=None):
    """Optional prefill from the website launcher. Coder/Runner runs pass none."""
    parser = argparse.ArgumentParser(description="NeuroNerds native PsychoPy task")
    parser.add_argument("--study-id", default="SELFTEST")
    parser.add_argument("--session", default=None, help="session number; defaults to the web session's, else 1")
    parser.add_argument("--web-session-id", default=None)
    args, _ = parser.parse_known_args(argv)
    if not re.fullmatch(ID_PATTERN, args.study_id):
        raise ValueError("--study-id: " + ID_HELP)
    match = None
    if args.web_session_id is not None:
        match = re.fullmatch(SESSION_PATTERN, args.web_session_id)
        if not match:
            raise ValueError("--web-session-id is not a station session identifier (sub-<ID>_ses-<NN>).")
    if args.session is None:
        args.session = match.group(2) if match else "01"
    args.session = session_label(args.session)
    return args


def session_label(value):
    """'1', '01' or '001' -> '01' (two digits, three from session 100 on)."""
    if not re.fullmatch(r"[0-9]{1,3}", str(value).strip()) or int(value) < 1:
        raise ValueError("Session: enter a session number from 1 to 999.")
    return "{:02d}".format(int(value))


def next_run_id(recordings, participant, session):
    """sub-<participant>_ses-<NN>_run-<NN>, one higher than the runs already saved for this session."""
    prefix = f"sub-{participant}_ses-{session}_run-"
    numbers = [int(item.name[len(prefix):]) for item in recordings.glob(prefix + "*")
               if re.fullmatch(re.escape(prefix) + r"[0-9]{2,3}", item.name)]
    return prefix + "{:02d}".format(max(numbers, default=0) + 1)


def output_devices():
    """PTB output devices as (dialog label, exact device name, details)."""
    import psychtoolbox.audio as ptb_audio
    devices = []
    for profile in ptb_audio.get_devices():
        if profile.get("NrOutputChannels", 0) > 0:
            name = profile["DeviceName"]
            label = f"{name}  [{int(profile['NrOutputChannels'])} ch, {int(profile.get('DefaultSampleRate', 0))} Hz]"
            devices.append((label, name, {"name": name, "index": int(profile["DeviceIndex"]),
                                          "channels": int(profile["NrOutputChannels"]),
                                          "default_sample_rate": profile.get("DefaultSampleRate"),
                                          "host_api": profile.get("HostAudioAPIName")}))
    if not devices:
        raise RuntimeError("No audio output devices were found.")
    return devices


def main():
    args = parse_args()
    from psychopy import prefs
    prefs.hardware["audioLib"] = ["ptb"]
    # sound is imported only after the output device is chosen and pinned below.
    from psychopy import core, event, gui, visual
    import numpy as np
    import psychtoolbox as ptb
    import serial
    from serial.tools import list_ports

    serial_ports = list_ports.comports()
    print("Serial ports:", [(p.device, p.description) for p in serial_ports])
    # macOS names usbmodem ports by USB location (e.g. usbmodem101 vs usbmodem1101),
    # so the TriggerHub's path changes with the physical port/hub; default to what is attached.
    trigger_candidates = sorted(p.device for p in serial_ports
                                if p.device.startswith("/dev/cu.usbmodem") or re.fullmatch(r"COM[0-9]+", p.device))
    default_port = trigger_candidates[0] if trigger_candidates else "/dev/cu.usbmodem101"
    devices = output_devices()
    print("Audio outputs:", [label for label, _, _ in devices])
    checks = ["MMBT-S in S mode and trigger cable connected",
              "Windows raw EEG recording will be started before SPACE",
              "Audio output at a low comfortable volume"]
    config = {"Study ID": args.study_id, "Session number": args.session, "MMBT-S port": default_port,
              "Trial count": [str(ENGINEERING_TRIALS), str(MAIN_TRIALS)], "Playback gain (0.01 to 1)": "0.1",
              # PsychoPy's "default" audio setting means the FIRST device PTB lists,
              # not the macOS system output, so the device is always chosen here.
              "Audio output (wired; not Bluetooth)": [label for label, _, _ in devices],
              "Full screen (required for data collection)": True,
              **{name: False for name in checks},
              "Publish LSL task markers (requires pylsl)": False}
    if not gui.DlgFromDict(config, title="NeuroNerds: native EEG task", sortKeys=False).OK:
        return
    for name in checks:
        if not config[name]:
            raise ValueError("Complete each equipment check before running.")
    device_label = config["Audio output (wired; not Bluetooth)"]
    audio_device = next(info for label, _, info in devices if label == device_label)
    prefs.hardware["audioDevice"] = [audio_device["name"]]
    from psychopy import sound
    participant = config["Study ID"].strip()
    if not re.fullmatch(ID_PATTERN, participant):
        raise ValueError("Study ID: " + ID_HELP)
    session = session_label(config["Session number"])
    port_name = config["MMBT-S port"].strip()
    if not (port_name.startswith("/dev/cu.") or re.fullmatch(r"COM[0-9]+", port_name)):
        raise ValueError("Enter the identified MMBT-S serial port.")
    if port_name not in {p.device for p in serial_ports}:
        raise ValueError(f"MMBT-S port {port_name} is not connected. Detected ports: "
                         f"{', '.join(trigger_candidates) or 'none'}. Check the TriggerHub USB cable.")
    gain = float(config["Playback gain (0.01 to 1)"])
    if not 0.01 <= gain <= 1.0:
        raise ValueError("Playback gain must be between 0.01 and 1.")
    recordings = ROOT / "recordings"
    recordings.mkdir(exist_ok=True)
    run_id = next_run_id(recordings, participant, session)
    folder = recordings / run_id
    folder.mkdir(exist_ok=False)
    seed = int(datetime.now().timestamp() * 1000000)
    schedule = make_schedule(int(config["Trial count"]), seed)
    break_trials = [row["trial"] for row in schedule if break_after(row["trial"], len(schedule))]
    expected = [12, 15] + [code for row in schedule for code in
                            (row["image_code"], row["tone_code"], 10, 11)
                            + ((BREAK_CODE,) if row["trial"] in break_trials else ())] + [13]
    metadata = {"run_id": run_id, "participant": participant, "session": session,
                "run": run_id.rsplit("-", 1)[1], "purpose": "worn_equipment_pilot", "seed": seed,
                "web_session_id": args.web_session_id,
                "audio_device_requested": audio_device,
                "fullscreen": bool(config["Full screen (required for data collection)"]),
                "max_consecutive_same_level": 2,
                "lsl_markers_enabled": config["Publish LSL task markers (requires pylsl)"],
                "created_utc": datetime.now(timezone.utc).isoformat(), "config": config,
                "playback_gain": gain, "status": "prepared", "eeg_recording_verified": False,
                "acoustic_calibration_verified": False, "physical_onsets_measured": False,
                "baseline_seconds": 30, "tone_seconds": 1,
                "rating_scale": {"min": RATING_MIN, "max": RATING_MAX,
                                 "labels": {str(RATING_MIN): "quietest", str(RATING_MAX): "loudest"}},
                "image_to_tone_soa_range_s": list(SOA_RANGE_S),
                "post_response_iti_range_s": list(ITI_RANGE_S),
                "pre_image_fixation_s": 1.0,
                "breaks_after_trials": break_trials, "break_min_seconds": BREAK_MIN_S,
                "breaks": [],  # filled in as they happen: after_trial, seconds (actual length)
                "pulse_requested_seconds": 0.05, "schedule": schedule,
                "expected_nonzero_codes": expected,
                "codes": {"1/2/3": "image: pleasant/neutral/unpleasant",
                          "4/5/6/7/8": "tone: 70/75/80/85/90 file label (category is the preceding image code)",
                          "9": "rest break start (ends when the next trial's image code follows)",
                          "10": "rating prompt", "11": "rating response",
                          "12": "run start", "13": "run complete",
                          "14": "abort/error", "15": "eyes-open baseline start"},
                "timing_warnings": [], "software_tone_marker_offsets_ms": [],
                "pilot_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "audio_verification": json.loads((ROOT / "web/assets/audio/verification.json").read_text())}
    (folder / "pilot_script_used.py").write_bytes(Path(__file__).read_bytes())

    def note_io_error(target, error):
        # Cloud-synced folders (OneDrive/iCloud) can stall a write with ETIMEDOUT.
        # Losing one log write must not end a participant's run; record it instead.
        metadata.setdefault("io_warnings", []).append(
            {"trial": active_trial, "file": target, "error": repr(error),
             "utc": datetime.now(timezone.utc).isoformat()})
        print(f"Write to {target} failed, continuing: {error!r}", flush=True)

    def save_metadata():
        try:
            (folder / "run.json").write_text(json.dumps(metadata, indent=2))
        except OSError as error:
            note_io_error("run.json", error)  # retried at the next save

    active_trial = 0
    save_metadata()
    port = win = None
    marker_outlet = None
    lsl_clock = None
    tones = {}
    pulse_started = None
    events_file = (folder / "events.csv").open("x", newline="")
    trials_file = (folder / "trials.csv").open("x", newline="")
    events_writer = csv.DictWriter(events_file, ["trial", "event", "code", "utc", "psychopy_s",
                                                "ptb_s", "scheduled_audio_ptb_s", "value"])
    events_writer.writeheader()
    trial_fields = ["trial", "image_id", "valence", "level_label", "image_sha256",
                    "audio_file", "playback_gain", "soa_s", "iti_s", "rating", "response_time_s"]
    trial_writer = csv.DictWriter(trials_file, trial_fields)
    trial_writer.writeheader()

    def log(label, code="", scheduled="", value=""):
        row = {"trial": active_trial, "event": label, "code": code,
               "utc": datetime.now(timezone.utc).isoformat(),
               "psychopy_s": core.getTime(), "ptb_s": ptb.GetSecs(),
               "scheduled_audio_ptb_s": scheduled, "value": value}
        try:
            events_writer.writerow(row)
            events_file.flush()
        except OSError as error:
            note_io_error("events.csv", error)  # unflushed rows stay buffered for the next flush

    def flush_trials():
        try:
            trials_file.flush()
        except OSError as error:
            note_io_error("trials.csv", error)

    def reset():
        nonlocal pulse_started
        if port is not None:
            if port.write(bytes([0])) != 1:
                raise IOError("MMBT-S zero write failed")
            log("reset_write_returned", 0)
        pulse_started = None

    def mark(code, label, scheduled="", value=""):
        nonlocal pulse_started
        requested_lsl_s = lsl_clock() if lsl_clock else None
        if pulse_started is not None:
            raise RuntimeError("A preceding trigger was not reset")
        log(label + "_write_requested", code, scheduled, value)
        if port.write(bytes([code])) != 1:
            raise IOError("MMBT-S write failed")
        pulse_started = core.getTime()
        log(label + "_write_returned", "", scheduled, value)
        if marker_outlet is not None:
            marker_outlet.push_sample([json.dumps({"run_id": run_id, "trial": active_trial,
                "event": label, "code": code, "value": value,
                "meaning": "software_trigger_request", "physical_onset_measured": False})],
                timestamp=requested_lsl_s)

    def tick():
        if event.getKeys(keyList=["escape"]):
            raise KeyboardInterrupt
        if pulse_started is not None and core.getTime() - pulse_started >= 0.050:
            reset()

    def phase(draw, duration, code=None, label="", value=""):
        phase_clock = core.Clock()
        first = True
        while first or phase_clock.getTime() < duration:
            tick()
            draw()
            if first:
                win.callOnFlip(phase_clock.reset)
                if code is not None:
                    win.callOnFlip(mark, code, label, "", value)
            win.flip()
            first = False
        # Complete any final pulse before the next phase.
        while pulse_started is not None:
            tick()
            core.wait(0.001)

    try:
        if metadata["lsl_markers_enabled"]:
            from pylsl import StreamInfo, StreamOutlet, local_clock
            lsl_clock = local_clock
            info = StreamInfo("NeuroNerds-Task", "Markers", 1, 0, "string", run_id)
            info.desc().append_child_value("timing", "software trigger requests; not measured acoustic onsets")
            marker_outlet = StreamOutlet(info)
            metadata["lsl_marker_source_id"] = run_id
            save_metadata()
        # Decode the supplied 24-bit PCM and duplicate the mono signal to stereo.
        for level, asset in inventory()["audio"].items():
            with wave.open(str(ROOT / "web" / asset.lstrip("/"))) as w:
                if (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) != (1, 3, 48000, 48000):
                    raise ValueError("Expected one-second, mono, 24-bit, 48-kHz audio")
                a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.uint8).reshape(-1, 3).astype(np.int32)
                x = a[:, 0] | (a[:, 1] << 8) | (a[:, 2] << 16)
                waveform = ((x ^ 0x800000) - 0x800000).astype(float) / 8388608
            tones[level] = sound.Sound(np.column_stack((waveform, waveform)), sampleRate=48000,
                                       stereo=True, hamming=False, volume=gain)
        if "ptb" not in type(tones["70"]).__module__:
            raise RuntimeError("PTB sound backend is required for this pilot")
        metadata["sound_backend"] = type(tones["70"]).__module__
        speaker = tones["70"].speaker
        metadata["audio_device_used"] = {"name": speaker.name, "index": speaker.index,
                                         "sample_rate": getattr(speaker, "sampleRateHz", None),
                                         "latency_class": getattr(speaker, "latencyClass", None)}
        if speaker.name != audio_device["name"]:
            raise RuntimeError(f"PsychoPy opened '{speaker.name}', not the chosen '{audio_device['name']}'")
        # Prime every actual PTB track silently before the recording start screen.
        # The first play can otherwise spend substantial time initializing audio.
        for tone in tones.values():
            tone.setVolume(0)
            tone.play(when=ptb.GetSecs() + 0.25)
            core.wait(1.40)
            tone.stop()
            tone.setVolume(gain)
        metadata["silent_audio_warmup_completed"] = True
        port = serial.Serial(port_name, baudrate=9600, bytesize=8, parity="N", stopbits=1,
                             timeout=0, write_timeout=1, xonxoff=False, rtscts=False, dsrdtr=False)
        port.rts = False
        port.dtr = True
        core.wait(2.0)
        reset()
        win = visual.Window(size=(1100, 780), fullscr=metadata["fullscreen"], units="height",
                            color=-0.3, waitBlanking=True)
        win.mouseVisible = False
        frame_rate = win.getActualFrameRate(nIdentical=20, nMaxFrames=240, nWarmUpFrames=20)
        metadata["measured_frame_rate_hz"] = frame_rate
        if frame_rate is None:
            metadata["timing_warnings"].append({"trial": 0, "reason": "frame rate could not be measured stably"})
        save_metadata()
        text = visual.TextStim(win, height=0.033, wrapWidth=1.3)
        fixation = visual.TextStim(win, text="+", height=0.07)
        patch = visual.Rect(win, pos=(0.64, 0.44), size=(0.055, 0.055), fillColor="white", lineColor="white")
        pictures = {}
        for row in schedule:
            path = ROOT / "web" / row["path"].lstrip("/")
            # Preserve aspect ratio inside a fixed display area.
            from PIL import Image
            with Image.open(path) as im:
                width, height = im.size
            ratio = width / height
            h = min(0.70, 1.16 / ratio)
            pictures[row["image_id"]] = visual.ImageStim(win, image=str(path), size=(h * ratio, h))
            # Prime texture drawing in the back buffer, without showing the image.
            pictures[row["image_id"]].draw()
            win.clearBuffer()

        def rest(done):
            """Rest break: at least BREAK_MIN_S with a countdown, then SPACE continues. ESC still stops and saves."""
            break_clock = core.Clock()
            header = f"Short break: {done} of {len(schedule)} trials done.\n\n"

            def countdown():
                left = math.ceil(max(0.0, BREAK_MIN_S - break_clock.getTime()))
                text.text = (header + "Relax, blink and stretch a little.\nPlease keep the headset on.\n\n"
                             f"You can continue in {left} s.")
                text.draw()

            phase(countdown, BREAK_MIN_S, BREAK_CODE, "break_start", str(done))
            text.text = header + "Press SPACE when you are ready to continue."
            event.clearEvents()  # a SPACE pressed during the countdown does not skip ahead
            while not event.getKeys(keyList=["space"]):
                tick()
                text.draw()
                win.flip()
            log("break_end", value=str(done))
            metadata["breaks"].append({"after_trial": done, "seconds": round(break_clock.getTime(), 1)})
            save_metadata()
            phase(fixation.draw, 2.0)  # settle on the fixation before the next trial begins

        breaks_note = (f"Short breaks after trials {' and '.join(map(str, break_trials))}.\n"
                       if break_trials else "")
        text.text = (f"Run: {run_id}\n\nOn WINDOWS: start raw EEG + Trigger recording.\n"
                     "Save it under exactly this run name; leave 5 seconds before SPACE.\n\n"
                     "First: 30 seconds looking quietly at +.\n"
                     f"Then: {len(schedule)} image + one-second tone trials.\n"
                     + breaks_note +
                     f"Audio: {audio_device['name']}\n"
                     f"Rate loudness with keys {RATING_MIN}-{RATING_MAX}. ESC stops and saves.\n\n"
                     "SPACE begins. No sound plays before you begin.")
        text.draw()
        win.flip()
        print("READY. Windows recording name:", run_id, flush=True)
        print("Output folder:", folder, flush=True)
        if "escape" in event.waitKeys(keyList=["space", "escape"]):
            raise KeyboardInterrupt
        metadata["status"] = "running"
        save_metadata()
        phase(fixation.draw, 1.0, 12, "run_start")
        phase(fixation.draw, 30.0, 15, "eyes_open_baseline")
        for row in schedule:
            active_trial = row["trial"]
            phase(fixation.draw, 1.0)
            picture = pictures[row["image_id"]]
            picture.draw()
            win.callOnFlip(mark, row["image_code"], "image", "", row["image_id"])
            win.flip()
            # Schedule immediately after image onset, a jittered 1-2 s ahead (row["soa_s"]),
            # so the tone cannot be anticipated from a fixed interval.
            # The trigger remains a software request; acoustic timing is unmeasured.
            target = win.getFutureFlipTime(targetTime=row["soa_s"], clock="ptb")
            tones[row["level_label"]].play(when=target)
            log("audio_scheduled", "", target, f'{row["audio_file"]}; soa_s={row["soa_s"]}')
            while win.getFutureFlipTime(clock="ptb") < target - 0.0001:
                tick()
                picture.draw()
                win.flip()
            onset_clock = core.Clock()
            picture.draw()
            patch.draw()
            def tone_marker():
                offset_ms = (ptb.GetSecs() - target) * 1000
                metadata["software_tone_marker_offsets_ms"].append({"trial": active_trial, "offset_ms": offset_ms})
                if abs(offset_ms) > 20:
                    metadata["timing_warnings"].append({"trial": active_trial,
                        "reason": "tone marker request differed from scheduled audio by over 20 ms", "offset_ms": offset_ms})
                mark(row["tone_code"], "tone", target, row["audio_file"])

            win.callOnFlip(tone_marker)
            win.callOnFlip(onset_clock.reset)
            win.flip()
            # Retain the picture until the scheduled one-second buffer is over.
            while ptb.GetSecs() < target + 1.12:
                tick()
                picture.draw()
                win.flip()
            phase(fixation.draw, 0.25)
            text.text = (f"How loud was the tone?\n\n{RATING_MIN} = quietest                 {RATING_MAX} = loudest\n\n"
                         f"Press a number from {RATING_MIN} to {RATING_MAX}.")
            event.clearEvents()
            response_clock = core.Clock()
            text.draw()
            win.callOnFlip(mark, 10, "rating_prompt")
            win.callOnFlip(response_clock.reset)
            win.flip()
            keys = []
            while not keys:
                tick()
                keys = event.getKeys(keyList=RATING_KEYS, timeStamped=response_clock)
                core.wait(0.001)
            key, rt = keys[0]
            # A very fast response must not truncate or overwrite the prompt pulse.
            while pulse_started is not None:
                tick()
                core.wait(0.001)
            core.wait(0.050)  # explicit low interval before the response pulse
            mark(11, "rating_response", value=key)
            trial_writer.writerow({"trial": active_trial, "image_id": row["image_id"],
                                   "valence": row["valence"], "level_label": row["level_label"],
                                   "image_sha256": row["sha256"], "audio_file": row["audio_file"],
                                   "playback_gain": gain, "soa_s": row["soa_s"], "iti_s": row["iti_s"],
                                   "rating": key, "response_time_s": rt})
            flush_trials()
            phase(fixation.draw, row["iti_s"])
            if active_trial in break_trials:
                rest(active_trial)
        active_trial = 0
        phase(fixation.draw, 1.0, 13, "run_complete")
        metadata["status"] = "completed"
        save_metadata()
        text.text = ("Pilot complete.\n\nOn WINDOWS: wait 5 seconds, then stop and save.\n"
                     "Keep the raw CSV + recording log with this run's Mac folder.\n\n"
                     "Saved EEG and markers still need verification.\nSPACE closes.")
        text.draw()
        win.flip()
        event.waitKeys(keyList=["space", "escape"])
    except BaseException as error:
        metadata["status"] = "aborted" if isinstance(error, KeyboardInterrupt) else "error"
        metadata["error"] = repr(error)
        if port is not None:
            try:
                reset()
                core.wait(0.050)
                mark(14, "abort")
                core.wait(0.050)
            except Exception:
                pass
        print("Pilot stopped:", repr(error), flush=True)
        if not isinstance(error, KeyboardInterrupt):
            raise
    finally:
        # Every step is attempted, so one failure cannot skip saving the final status.
        def attempt(step):
            try:
                step()
            except Exception as cleanup_error:
                print("Cleanup step failed:", repr(cleanup_error), flush=True)

        for tone in tones.values():
            attempt(tone.stop)
        if port is not None:
            attempt(reset)
            attempt(port.close)
        if win is not None:
            attempt(win.close)
        attempt(events_file.close)
        attempt(trials_file.close)
        metadata["finished_utc"] = datetime.now(timezone.utc).isoformat()
        save_metadata()
        print("Saved:", folder, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        (ROOT / "last_startup_error.txt").write_text(traceback.format_exc())
        raise
