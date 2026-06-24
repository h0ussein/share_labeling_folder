"""Blind-safe rep pre-segmentation for the push-up labeling tool.

Writes labeling/rep_segments.json mapping clip_id -> [{start_t, end_t}, ...].
ONLY rep BOUNDARIES are produced -- never a score, fault, or overlay -- so this stays
blind-safe (a boundary is not a form judgment, just an accelerator).

Method: run MediaPipe Pose over each clip, take a vertical signal (nose / shoulder
midpoint y), smooth it, and find the down-up cycles (one rep = a descent to a trough
and back up). If MediaPipe / OpenCV aren't installed, this script does nothing useful
and the labeler just marks reps manually -- the pretag is an accelerator, not a
dependency.

Usage:  python labeling/pretag_reps.py
Env:    PUSHUP_VIDEO_DIR (same default as the server)
"""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEO_DIR = Path(os.environ.get("PUSHUP_VIDEO_DIR", ROOT / "videos")).resolve()
OUT = Path(__file__).resolve().parent / "rep_segments.json"
MANIFEST = Path(__file__).resolve().parent / "manifest.json"


def _smooth(xs, k=5):
    if len(xs) < k:
        return xs
    out = []
    half = k // 2
    for i in range(len(xs)):
        lo, hi = max(0, i - half), min(len(xs), i + half + 1)
        out.append(sum(xs[lo:hi]) / (hi - lo))
    return out


def _find_reps(times, signal):
    """signal: vertical position over time (larger = lower body, i.e. bottom of push-up).
    A rep is top -> bottom -> top. Detect troughs (local maxima of 'lowness') with a
    prominence gate, then bound each rep at the midpoints between adjacent peaks."""
    if len(signal) < 6:
        return []
    sig = _smooth(signal, 7)
    lo, hi = min(sig), max(sig)
    rng = hi - lo
    if rng < 1e-6:
        return []
    norm = [(s - lo) / rng for s in sig]
    # troughs = bottom of the push-up = local maxima of norm above a threshold
    thr = 0.55
    peaks = []
    for i in range(1, len(norm) - 1):
        if norm[i] >= norm[i - 1] and norm[i] >= norm[i + 1] and norm[i] >= thr:
            if not peaks or i - peaks[-1] > max(3, len(norm) // 50):
                peaks.append(i)
    reps = []
    for j, p in enumerate(peaks):
        left = (peaks[j - 1] + p) // 2 if j > 0 else max(0, p - (peaks[1] - peaks[0]) // 2 if len(peaks) > 1 else p - 3)
        right = (peaks[j + 1] + p) // 2 if j < len(peaks) - 1 else min(len(times) - 1, p + (p - peaks[j - 1]) // 2 if j > 0 else p + 3)
        st, en = times[max(0, left)], times[min(len(times) - 1, right)]
        if en > st:
            reps.append({"start_t": round(st, 3), "end_t": round(en, 3)})
    return reps


def main():
    try:
        import cv2
        import mediapipe as mp
    except ImportError:
        print("MediaPipe/OpenCV not installed — skipping pretag. Mark reps manually in the UI.")
        print("  (pip install mediapipe opencv-python  to enable)")
        return 0

    if MANIFEST.exists():
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        items = [(m["clip_id"], Path(m["path"])) for m in manifest.values()]
    else:
        files = sorted(VIDEO_DIR.rglob("*.mp4"), key=lambda p: str(p).lower())
        items = [(p.stem, p) for p in files]  # clip_id = filename stem (matches server)

    pose = mp.solutions.pose.Pose(static_image_mode=False, model_complexity=1)
    result = {}
    for clip_id, path in items:
        cap = cv2.VideoCapture(str(path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        times, ys = [], []
        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            # subsample to ~15fps for speed
            if idx % max(1, int(round(fps / 15))) == 0:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                res = pose.process(rgb)
                if res.pose_landmarks:
                    lm = res.pose_landmarks.landmark
                    # shoulder midpoint y (normalized 0..1, larger = lower in frame)
                    y = (lm[11].y + lm[12].y) / 2.0
                    times.append(idx / fps)
                    ys.append(y)
            idx += 1
        cap.release()
        reps = _find_reps(times, ys)
        result[clip_id] = reps
        print(f"{clip_id}: {len(reps)} reps")

    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nwrote {OUT} ({len(result)} clips)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
