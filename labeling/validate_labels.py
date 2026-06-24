"""Validate eval/pushup_form_labels.json.

Label <-> video mapping (ALL labels) -- the "is every label on the right video?" check:
  - each label's clip_id equals its video's filename stem
  - the referenced video file actually exists in the videos folder
  - no two labels point at the same video

Checks every `verified` clip is well-formed:
  - has a clip-level form_band in 1..5
  - has >= 1 rep, each rep has a form_band and a valid time window
  - all fault ids exist in the taxonomy
  - severity faults carry a severity; hip_sag/hip_pike carry a line_onset
  - faults_present equals the union of rep + clip fault ids
Also reports partials (in_progress / seed) so you know what's left.

Usage:  python labeling/validate_labels.py
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from labeling import taxonomy  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LABELS_FILE = Path(os.environ.get("PUSHUP_LABELS", ROOT / "eval" / "pushup_form_labels.json"))
VIDEO_DIR = Path(os.environ.get("PUSHUP_VIDEO_DIR", ROOT / "videos"))


def check_video_mapping(data):
    """Every label's clip_id must equal its video filename stem, the video must exist on
    disk, and no two labels may point at the same video."""
    errs = []
    on_disk = {p.name for p in VIDEO_DIR.glob("**/*.mp4")} if VIDEO_DIR.exists() else set()
    seen = {}
    for c in data:
        cid = c.get("clip_id", "?")
        vid = c.get("video")
        if not vid:
            errs.append(f"{cid}: missing 'video' field")
            continue
        if cid != os.path.splitext(vid)[0]:
            errs.append(f"{cid}: clip_id does not match its video '{vid}'")
        if on_disk and vid not in on_disk:
            errs.append(f"{cid}: video file '{vid}' not found in {VIDEO_DIR.name}/")
        if vid in seen:
            errs.append(f"video '{vid}' is referenced by two labels: {seen[vid]} and {cid}")
        seen[vid] = cid
    return errs


def validate_clip(c):
    errs = []
    cid = c.get("clip_id", "?")

    def check_fault(f, where):
        fid = f.get("id")
        if fid not in taxonomy.FAULT_IDS:
            errs.append(f"{cid}: {where}: unknown fault id '{fid}'")
            return
        if fid in taxonomy.SEVERITY_FAULT_IDS and f.get("severity") not in taxonomy.ENUMS["severity"]:
            errs.append(f"{cid}: {where}: fault '{fid}' missing/invalid severity")
        if fid in taxonomy.ONSET_FAULT_IDS and f.get("line_onset") not in taxonomy.ENUMS["line_onset"]:
            errs.append(f"{cid}: {where}: fault '{fid}' missing/invalid line_onset")
        # knee_action is optional (older knees_down labels predate it); only flag a bad value
        if fid in taxonomy.KNEE_ACTION_FAULT_IDS and f.get("knee_action") is not None \
                and f["knee_action"] not in taxonomy.ENUMS["knee_action"]:
            errs.append(f"{cid}: {where}: fault '{fid}' invalid knee_action")

    if c.get("form_band") not in taxonomy.FORM_BANDS:
        errs.append(f"{cid}: clip form_band not in 1..5")

    reps = c.get("reps") or []
    if not reps:
        errs.append(f"{cid}: no reps")
    for rep in reps:
        ri = rep.get("rep_index", "?")
        if rep.get("form_band") not in taxonomy.FORM_BANDS:
            errs.append(f"{cid}: rep {ri}: form_band not in 1..5")
        st, en = rep.get("start_t"), rep.get("end_t")
        if not (isinstance(st, (int, float)) and isinstance(en, (int, float)) and en > st):
            errs.append(f"{cid}: rep {ri}: bad time window {st}..{en}")
        for f in rep.get("faults") or []:
            check_fault(f, f"rep {ri}")

    for f in c.get("clip_faults") or []:
        check_fault(f, "clip_faults")

    # faults_present must equal union of rep + clip ids
    union = {f["id"] for f in (c.get("clip_faults") or [])}
    for rep in reps:
        union.update(f["id"] for f in (rep.get("faults") or []))
    if set(c.get("faults_present") or []) != union:
        errs.append(f"{cid}: faults_present out of sync with rep/clip faults")

    return errs


def main():
    if not LABELS_FILE.exists():
        print(f"no labels file at {LABELS_FILE}")
        return 1
    data = json.loads(LABELS_FILE.read_text(encoding="utf-8"))
    verified = [c for c in data if c.get("label_status") == "verified"]
    partials = [c for c in data if c.get("label_status") in ("in_progress", "seed")]

    map_errs = check_video_mapping(data)
    all_errs = []
    for c in verified:
        all_errs += validate_clip(c)

    print(f"clips total      : {len(data)}")
    print(f"verified         : {len(verified)}")
    print(f"in progress/seed : {len(partials)}")
    if partials:
        print("  partial:", ", ".join(c.get("clip_id", "?") for c in partials[:20])
              + (" ..." if len(partials) > 20 else ""))

    if map_errs:
        print(f"\nVIDEO MAPPING — {len(map_errs)} problem(s):")
        for e in map_errs:
            print("  -", e)
    else:
        print("\nvideo mapping    : OK (every label is on its correct, existing video)")

    if all_errs:
        print(f"\nFAILED — {len(all_errs)} problem(s) in verified clips:")
        for e in all_errs:
            print("  -", e)
        return 1
    if map_errs:
        return 1
    print("\nOK — all verified clips are well-formed and on the right videos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
