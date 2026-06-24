"""Controlled vocabulary for the push-up form labeling tool.

This is the SINGLE source of truth for faults + metadata enums. The UI is rendered
entirely from `get_taxonomy()` (served at GET /api/taxonomy), so adding a fault or an
enum value is a one-line data change here -- never a UI edit.

The list is GENERAL: it covers the common push-up mistakes a lifter can make, not just
the ones present in any particular video folder.
"""

# Each fault:
#   id              -- stable key stored in the labels JSON
#   label           -- text shown to the labeler
#   category        -- UI grouping
#   maps_to         -- analyzer submetric (for the future benchmark); None = not mapped yet
#   severity        -- if True, the labeler also picks mild/severe
#   scope           -- "rep" | "clip" | "rep/clip" (where it usually applies)
#   detectable_now  -- whether the current analyzer can flag it ("yes"/"no"/"partial")
#   needs_onset     -- if True, requires the line_onset attribute (under_load_only/from_start)
FAULTS = [
    # --- body line (the signature push-up faults: back drops down vs. piked up) ---
    {
        "id": "hip_sag",
        "label": "Hips/lower back SAG (belly drops toward floor, lumbar hyperextension)",
        "category": "body_line",
        "maps_to": "body_line",
        "severity": True,
        "scope": "rep",
        "detectable_now": "partial",
        "needs_onset": True,
    },
    {
        "id": "hip_pike",
        "label": "Hips PIKE up (butt in the air, inverted-V)",
        "category": "body_line",
        "maps_to": "body_line",
        "severity": True,
        "scope": "rep",
        "detectable_now": "partial",
        "needs_onset": True,
    },
    {
        "id": "worming",
        "label": "Body uncouples (chest rises first, hips lag -- 'the worm/snake')",
        "category": "body_line",
        "maps_to": "body_line",
        "severity": True,
        "scope": "rep",
        "detectable_now": "no",
    },
    {
        "id": "rests_on_floor",
        "label": "Lies down / rests on the floor at the bottom (chest or body touches the "
                 "ground, loses tension instead of stopping just above it)",
        "category": "body_line",
        "maps_to": "body_line",
        "severity": True,
        "scope": "rep",
        "detectable_now": "no",
    },
    {
        "id": "not_rigid_core",
        "label": "General loss of plank rigidity / wobble (not clearly sag or pike)",
        "category": "body_line",
        "maps_to": "body_line",
        "severity": False,
        "scope": "clip",
        "detectable_now": "no",
    },
    # --- depth / range of motion ---
    {
        "id": "partial_rom_top",
        "label": "Doesn't go low enough (chest stays high, elbows > ~90 deg)",
        "category": "depth",
        "maps_to": "depth",
        "severity": True,
        "scope": "rep",
        "detectable_now": "yes",
    },
    {
        "id": "incomplete_lockout",
        "label": "Doesn't fully extend arms at the top",
        "category": "lockout",
        "maps_to": "lockout",
        "severity": False,
        "scope": "rep",
        "detectable_now": "yes",
    },
    # --- elbows ---
    {
        "id": "elbow_flare",
        "label": "Elbows flare out wide (~90 deg 'T', not tucked)",
        "category": "elbows",
        "maps_to": "elbow_angle",
        "severity": True,
        "scope": "rep",
        "detectable_now": "partial",
    },
    {
        "id": "elbows_too_tucked",
        "label": "Elbows pinned too tight to the ribs",
        "category": "elbows",
        "maps_to": "elbow_angle",
        "severity": False,
        "scope": "rep",
        "detectable_now": "no",
    },
    # --- hand / setup ---
    {
        "id": "hands_too_wide",
        "label": "Hands placed too wide",
        "category": "setup",
        "maps_to": "hand_width",
        "severity": False,
        "scope": "rep/clip",
        "detectable_now": "partial",
    },
    {
        "id": "hands_too_narrow",
        "label": "Hands placed too narrow (unless diamond variant)",
        "category": "setup",
        "maps_to": "hand_width",
        "severity": False,
        "scope": "rep/clip",
        "detectable_now": "partial",
    },
    {
        "id": "hands_too_forward",
        "label": "Hands too far forward / out in front of shoulders",
        "category": "setup",
        "maps_to": None,
        "severity": False,
        "scope": "rep/clip",
        "detectable_now": "no",
    },
    {
        "id": "feet_too_wide",
        "label": "Feet very wide (over-stable / easier -- note for difficulty)",
        "category": "setup",
        "maps_to": None,
        "severity": False,
        "scope": "clip",
        "detectable_now": "no",
    },
    # --- neck / head ---
    {
        "id": "neck_crane_up",
        "label": "Cranes neck / looks up (head extends)",
        "category": "neck",
        "maps_to": "neck_angle",
        "severity": False,
        "scope": "rep",
        "detectable_now": "no",
    },
    {
        "id": "head_drops",
        "label": "Head/chin drops, forward-head (looks straight down / tucks)",
        "category": "neck",
        "maps_to": "neck_angle",
        "severity": False,
        "scope": "rep",
        "detectable_now": "no",
    },
    # --- shoulders ---
    {
        "id": "shoulder_shrug",
        "label": "Shoulders shrug up toward the ears",
        "category": "shoulders",
        "maps_to": None,
        "severity": False,
        "scope": "rep",
        "detectable_now": "no",
    },
    {
        "id": "flared_scapula",
        "label": "Shoulder blades wing out / no scapular control at the bottom",
        "category": "shoulders",
        "maps_to": None,
        "severity": True,
        "scope": "rep",
        "detectable_now": "no",
    },
    # --- symmetry ---
    {
        "id": "asymmetric_push",
        "label": "Uneven push -- one arm/side leads or is lower",
        "category": "other",
        "maps_to": None,
        "severity": True,
        "scope": "rep",
        "detectable_now": "no",
    },
    {
        "id": "partial_one_side",
        "label": "One arm bends much more than the other (twisting)",
        "category": "other",
        "maps_to": None,
        "severity": True,
        "scope": "rep",
        "detectable_now": "no",
    },
    # --- tempo ---
    {
        "id": "bouncing_reps",
        "label": "Bounces off the bottom / uses momentum (no pause/control)",
        "category": "tempo",
        "maps_to": "tempo",
        "severity": True,
        "scope": "rep",
        "detectable_now": "partial",
    },
    {
        "id": "too_fast",
        "label": "Reps too fast / no eccentric (lowering) control",
        "category": "tempo",
        "maps_to": "tempo",
        "severity": False,
        "scope": "rep",
        "detectable_now": "partial",
    },
    # --- scaling ---
    {
        "id": "knees_down_start",
        "label": "Knees on the ground from the start (push-up done from the knees when "
                 "full push-ups were expected)",
        "category": "scaling",
        "maps_to": None,
        "severity": False,
        "scope": "rep",
        "detectable_now": "no",
    },
    {
        "id": "knees_down",
        "label": "Knees touch / drop to the ground during the rep "
                 "(when full push-ups were expected)",
        "category": "scaling",
        "maps_to": None,
        "severity": False,
        "scope": "rep",
        "detectable_now": "no",
        # when checked, also capture what he does after the knees touch:
        "needs_knee_action": True,
    },
]

CATEGORIES = [
    "body_line",
    "depth",
    "lockout",
    "elbows",
    "setup",
    "neck",
    "shoulders",
    "tempo",
    "scaling",
    "other",
]

# Metadata enums (also data-driven in the UI)
ENUMS = {
    "camera_view": ["side", "front", "angled", "rear", "top", "other"],
    "clothing_fit": ["fitted", "normal", "baggy"],
    "variant": [
        "standard",
        "knee",
        "incline",
        "decline",
        "diamond",
        "wide",
        "archer",
        "other",
    ],
    "severity": ["mild", "severe"],
    # for hip_sag / hip_pike -- when did the body line break?
    "line_onset": ["under_load_only", "from_start"],
    # for knees_down -- once the knees touch, what does he do?
    #   pulled_back_up = lifts the knees back off the ground (quick touch)
    #   left_until_up  = leaves the knees down until he presses back up (cheats the press)
    "knee_action": ["pulled_back_up", "left_until_up"],
}

FORM_BANDS = [1, 2, 3, 4, 5]  # 1 = dangerous/failing, 5 = textbook


def get_taxonomy():
    """Everything the UI needs to render itself."""
    return {
        "faults": FAULTS,
        "categories": CATEGORIES,
        "enums": ENUMS,
        "form_bands": FORM_BANDS,
    }


# Convenience lookups used by the server for validation
FAULT_IDS = {f["id"] for f in FAULTS}
SEVERITY_FAULT_IDS = {f["id"] for f in FAULTS if f["severity"]}
ONSET_FAULT_IDS = {f["id"] for f in FAULTS if f.get("needs_onset")}
KNEE_ACTION_FAULT_IDS = {f["id"] for f in FAULTS if f.get("needs_knee_action")}
