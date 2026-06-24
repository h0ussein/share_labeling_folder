"""Push-Up Form Labeling Tool -- standalone FastAPI app.

Blind, single-user labeling tool. Point it at a folder of push-up .mp4 clips; for each
clip record an overall 1-5 form band, a per-rep 1-5 band, the faults present (from
taxonomy.py), and a little metadata. Output is eval/pushup_form_labels.json.

Run:
    python -m uvicorn labeling.server:app --port 8011 --reload
or:
    python labeling/server.py

Config (env vars, all optional):
    PUSHUP_VIDEO_DIR   folder of .mp4 (default: ./videos, scanned recursively)
    PUSHUP_LABELS      labels JSON path (default: ./eval/pushup_form_labels.json)
    PUSHUP_PORT        port (default: 8011)
"""

import json
import mimetypes
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import taxonomy

# --------------------------------------------------------------------------- paths
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VIDEO_DIR = Path(os.environ.get("PUSHUP_VIDEO_DIR", ROOT / "videos")).resolve()
LABELS_FILE = Path(os.environ.get("PUSHUP_LABELS", ROOT / "eval" / "pushup_form_labels.json")).resolve()
REP_SEGMENTS_FILE = HERE / "rep_segments.json"
MANIFEST_FILE = HERE / "manifest.json"
PORT = int(os.environ.get("PUSHUP_PORT", "8011"))

LABELS_FILE.parent.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Push-Up Form Labeling Tool")
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
templates = Jinja2Templates(directory=str(HERE / "templates"))


# --------------------------------------------------------------------- manifest / scan
def _scan_videos():
    """Return every .mp4 under VIDEO_DIR (recursive), sorted by relative path.

    Ids are assigned by _build_manifest (the filename stem), not here.
    """
    files = sorted(
        (p for p in VIDEO_DIR.rglob("*.mp4") if p.is_file()),
        key=lambda p: str(p.relative_to(VIDEO_DIR)).lower(),
    )
    return files


def _build_manifest(existing=None):
    """Build the clip_id -> file mapping.

    The clip_id IS the video's filename stem (e.g. "7" for "7.mp4"), so every label in
    the JSON is tied to its video by name and the labels file is usable next to the
    videos. A stem is inherently stable -- the same file always yields the same id -- so
    ids never shift when other videos are added or removed. `videos/` (or
    PUSHUP_VIDEO_DIR) is the live source folder; drop more .mp4 in (top level or any
    subfolder) any time. `existing` is accepted for call-compatibility but not needed for
    stability. Collisions (same stem in two subfolders) fall back to the relative path.
    """
    manifest = {}
    for p in _scan_videos():
        rel = p.relative_to(VIDEO_DIR)
        clip_id = p.stem
        if clip_id in manifest:  # rare: same filename in different subfolders
            clip_id = str(rel.with_suffix("")).replace(os.sep, "_").replace("/", "_")
        manifest[clip_id] = {
            "clip_id": clip_id,
            "path": str(p),
            "rel_path": str(rel),
            "filename": p.name,
            "source_folder": rel.parts[0] if len(rel.parts) > 1 else "",
        }
    return manifest


def _read_saved_manifest():
    if MANIFEST_FILE.exists():
        try:
            return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, KeyError):
            pass
    return {}


def _load_manifest():
    """Merge the saved manifest with whatever is in the folder now, persist, return."""
    manifest = _build_manifest(_read_saved_manifest())
    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _rescan_manifest():
    """Re-scan the folder for newly added/removed videos without restarting. Existing
    ids are preserved (uses the in-memory manifest as the base)."""
    global MANIFEST
    before = set(MANIFEST)
    MANIFEST = _build_manifest(MANIFEST)
    MANIFEST_FILE.write_text(json.dumps(MANIFEST, indent=2), encoding="utf-8")
    added = sorted(set(MANIFEST) - before)
    removed = sorted(before - set(MANIFEST))
    return added, removed


MANIFEST = _load_manifest()


# --------------------------------------------------------------------------- duration
_DURATION_CACHE = {}


def _probe_duration(path):
    """Best-effort duration in seconds via ffprobe; None if unavailable (UI falls back
    to the browser-reported duration)."""
    if path in _DURATION_CACHE:
        return _DURATION_CACHE[path]
    dur = None
    try:
        out = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", path,
            ],
            capture_output=True, text=True, timeout=15,
        )
        val = out.stdout.strip()
        if val:
            dur = round(float(val), 3)
    except (FileNotFoundError, subprocess.SubprocessError, ValueError):
        dur = None
    _DURATION_CACHE[path] = dur
    return dur


# --------------------------------------------------------------------------- labels io
def _load_labels():
    if LABELS_FILE.exists():
        try:
            data = json.loads(LABELS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return {c["clip_id"]: c for c in data if "clip_id" in c}
        except json.JSONDecodeError:
            pass
    return {}


def _save_labels(labels_by_id):
    """Atomic write: temp file + rename so a crash never corrupts the labels file."""
    ordered = [labels_by_id[cid] for cid in MANIFEST if cid in labels_by_id]
    # include any labels whose clip_id is no longer in the manifest (don't lose work)
    for cid, obj in labels_by_id.items():
        if cid not in MANIFEST:
            ordered.append(obj)
    tmp = LABELS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ordered, indent=2), encoding="utf-8")
    os.replace(tmp, LABELS_FILE)


def _prune_orphan_labels():
    """Remove labels whose video no longer exists (clip_id not in the current manifest).

    Called on startup and on rescan, so deleting a video from the folder also drops its
    label. A timestamped backup of the labels file is written BEFORE anything is removed
    (only when there is actually something to prune), so nothing is ever truly lost.
    Returns the list of removed clip_ids.
    """
    labels = _load_labels()
    orphans = [cid for cid in labels if cid not in MANIFEST]
    if not orphans:
        return []
    backup_dir = LABELS_FILE.parent / "backups"
    backup_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = backup_dir / f"{LABELS_FILE.stem}.backup-{ts}.json"
    backup.write_text(LABELS_FILE.read_text(encoding="utf-8"), encoding="utf-8")
    for cid in orphans:
        del labels[cid]
    _save_labels(labels)
    print(f"[labeling] pruned {len(orphans)} orphaned label(s) for deleted videos: "
          f"{', '.join(orphans)}")
    print(f"[labeling] backup of previous labels: {backup.name}")
    return orphans


def _load_rep_segments():
    if REP_SEGMENTS_FILE.exists():
        try:
            return json.loads(REP_SEGMENTS_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def _empty_label(clip_id):
    meta = MANIFEST.get(clip_id, {})
    return {
        "clip_id": clip_id,
        "video": meta.get("filename", ""),   # actual video file name (e.g. "7.mp4")
        "exercise": "pushup",
        "scoreable": True,
        "camera_view": "side",
        "clothing_fit": "normal",
        "lifter_id": "",
        "variant": "standard",
        "true_reps": 0,
        "form_band": None,
        "faults_present": [],
        "clip_faults": [],
        "reps": [],
        "label_status": "in_progress",
        "note": "",
        # server-side only ground-truth hint, never shown in the UI
        "_source_folder": meta.get("source_folder", ""),
    }


# --------------------------------------------------------------------- validation / save
def _validate_and_normalize(clip_id, payload):
    """Validate an incoming label object against the taxonomy and normalize it.
    Recomputes faults_present (union of rep faults + clip faults) so it's never hand-edited.
    """
    obj = _empty_label(clip_id)

    # scalar metadata with enum checks
    def enum(field, default):
        v = payload.get(field, default)
        return v if v in taxonomy.ENUMS.get(field, [v]) else default

    obj["scoreable"] = bool(payload.get("scoreable", True))
    obj["camera_view"] = enum("camera_view", "side")
    obj["clothing_fit"] = enum("clothing_fit", "normal")
    obj["variant"] = enum("variant", "standard")
    obj["lifter_id"] = str(payload.get("lifter_id", ""))[:64]
    obj["note"] = str(payload.get("note", ""))

    try:
        obj["true_reps"] = max(0, int(payload.get("true_reps") or 0))
    except (TypeError, ValueError):
        obj["true_reps"] = 0

    fb = payload.get("form_band")
    obj["form_band"] = fb if fb in taxonomy.FORM_BANDS else None

    status = payload.get("label_status", "in_progress")
    obj["label_status"] = status if status in ("seed", "in_progress", "verified") else "in_progress"

    def clean_fault(f):
        fid = f.get("id")
        if fid not in taxonomy.FAULT_IDS:
            return None
        out = {"id": fid}
        if fid in taxonomy.SEVERITY_FAULT_IDS:
            sev = f.get("severity")
            out["severity"] = sev if sev in taxonomy.ENUMS["severity"] else "mild"
        if fid in taxonomy.ONSET_FAULT_IDS:
            ons = f.get("line_onset")
            out["line_onset"] = ons if ons in taxonomy.ENUMS["line_onset"] else "under_load_only"
        if fid in taxonomy.KNEE_ACTION_FAULT_IDS:
            ka = f.get("knee_action")
            out["knee_action"] = ka if ka in taxonomy.ENUMS["knee_action"] else "pulled_back_up"
        return out

    # clip-wide faults
    clip_faults = []
    for f in payload.get("clip_faults", []) or []:
        c = clean_fault(f if isinstance(f, dict) else {"id": f})
        if c:
            clip_faults.append(c)
    obj["clip_faults"] = clip_faults

    # per-rep
    reps = []
    for i, rep in enumerate(payload.get("reps", []) or [], start=1):
        rb = rep.get("form_band")
        rep_faults = []
        for f in rep.get("faults", []) or []:
            c = clean_fault(f if isinstance(f, dict) else {"id": f})
            if c:
                rep_faults.append(c)
        try:
            start_t = round(float(rep.get("start_t", 0.0)), 3)
        except (TypeError, ValueError):
            start_t = 0.0
        try:
            end_t = round(float(rep.get("end_t", 0.0)), 3)
        except (TypeError, ValueError):
            end_t = 0.0
        reps.append({
            "rep_index": int(rep.get("rep_index", i)),
            "start_t": start_t,
            "end_t": end_t,
            "form_band": rb if rb in taxonomy.FORM_BANDS else None,
            "faults": rep_faults,
            "note": str(rep.get("note", "")),
        })
    obj["reps"] = reps

    # auto-derive faults_present (compat field): union of rep + clip fault ids
    present = {c["id"] for c in clip_faults}
    for rep in reps:
        present.update(c["id"] for c in rep["faults"])
    obj["faults_present"] = sorted(present)

    obj["video"] = MANIFEST.get(clip_id, {}).get("filename", obj.get("video", ""))
    obj["_source_folder"] = MANIFEST.get(clip_id, {}).get("source_folder", "")
    return obj


# --------------------------------------------------------------------------- routes
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/taxonomy")
def api_taxonomy():
    return taxonomy.get_taxonomy()


@app.get("/api/clips")
def api_clips():
    labels = _load_labels()
    out = []
    for clip_id, meta in MANIFEST.items():
        lab = labels.get(clip_id)
        out.append({
            "clip_id": clip_id,
            "filename": meta["filename"],
            "duration_s": _probe_duration(meta["path"]),
            "label_status": lab.get("label_status", "todo") if lab else "todo",
        })
    n_verified = sum(1 for c in out if c["label_status"] == "verified")
    return {"clips": out, "total": len(out), "verified": n_verified}


@app.post("/api/rescan")
def api_rescan():
    """Pick up videos added to (or removed from) the source folder without a restart.
    Each clip id is the video's filename stem, so ids are stable. Labels for videos
    that were deleted are pruned (with a backup)."""
    added, removed = _rescan_manifest()
    pruned = _prune_orphan_labels()
    return {"total": len(MANIFEST), "added": added, "removed": removed, "pruned": pruned}


@app.get("/api/clip/{clip_id}")
def api_clip(clip_id: str):
    if clip_id not in MANIFEST:
        raise HTTPException(404, "unknown clip")
    labels = _load_labels()
    label = labels.get(clip_id) or _empty_label(clip_id)
    segs = _load_rep_segments().get(clip_id, [])
    # strip server-only fields before sending to the (blind) UI
    safe = {k: v for k, v in label.items() if not k.startswith("_")}
    return {
        "clip_id": clip_id,
        "label": safe,
        "rep_segments": segs,
        "duration_s": _probe_duration(MANIFEST[clip_id]["path"]),
    }


@app.post("/api/label/{clip_id}")
async def api_save_label(clip_id: str, request: Request):
    if clip_id not in MANIFEST:
        raise HTTPException(404, "unknown clip")
    payload = await request.json()
    obj = _validate_and_normalize(clip_id, payload)
    labels = _load_labels()
    labels[clip_id] = obj
    _save_labels(labels)
    safe = {k: v for k, v in obj.items() if not k.startswith("_")}
    return {"ok": True, "label": safe}


@app.get("/api/export")
def api_export():
    if LABELS_FILE.exists():
        return FileResponse(str(LABELS_FILE), media_type="application/json",
                            filename=LABELS_FILE.name)
    return JSONResponse([])


# --------------------------------------------------------------------- media + Range
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


@app.get("/media/{clip_id}")
def media(clip_id: str, request: Request):
    """Serve a clip with HTTP Range support (mandatory for browser scrubbing/seeking)."""
    if clip_id not in MANIFEST:
        raise HTTPException(404, "unknown clip")
    path = Path(MANIFEST[clip_id]["path"])
    if not path.exists():
        raise HTTPException(404, "file missing")
    file_size = path.stat().st_size
    content_type = mimetypes.guess_type(str(path))[0] or "video/mp4"
    range_header = request.headers.get("range")

    if range_header is None:
        return FileResponse(str(path), media_type=content_type)

    m = _RANGE_RE.match(range_header)
    if not m:
        raise HTTPException(416, "invalid range")
    start = int(m.group(1)) if m.group(1) else 0
    end = int(m.group(2)) if m.group(2) else file_size - 1
    end = min(end, file_size - 1)
    if start > end or start >= file_size:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})
    length = end - start + 1

    def iterfile():
        with open(path, "rb") as f:
            f.seek(start)
            remaining = length
            chunk = 1024 * 256
            while remaining > 0:
                data = f.read(min(chunk, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
        "Content-Type": content_type,
    }
    return StreamingResponse(iterfile(), status_code=206, headers=headers)


# On import (covers both `python -m labeling.server` and `uvicorn labeling.server:app`):
# drop labels whose video was deleted from the folder, with a backup. Runs here, after
# all helpers are defined, because MANIFEST is already built above.
_prune_orphan_labels()


if __name__ == "__main__":
    import uvicorn

    print(f"[labeling] video dir : {VIDEO_DIR}")
    print(f"[labeling] labels    : {LABELS_FILE}")
    print(f"[labeling] clips     : {len(MANIFEST)}")
    print(f"[labeling] open      : http://127.0.0.1:{PORT}/")
    uvicorn.run("labeling.server:app", host="127.0.0.1", port=PORT, reload=False)
