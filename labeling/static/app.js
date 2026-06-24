"use strict";
// Push-Up Form Labeling Tool — blind, keyboard-first single-page UI.

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const state = {
  tax: null,
  clips: [],
  total: 0,
  verified: 0,
  curId: null,
  label: null,        // current clip label object (editable)
  segs: [],           // auto rep segments [{start_t,end_t}]
  duration: 0,
  activeRep: -1,      // index into label.reps, -1 = none focused (clip-level)
  loopRep: false,
  fps: 30,            // assumed frame rate for frame-stepping
  saveTimer: null,
};

const video = $("#video");

// ---------------------------------------------------------------- bootstrapping
async function boot() {
  state.tax = await (await fetch("/api/taxonomy")).json();
  buildMetaDropdowns();
  buildClipBand();
  await loadClips();
  wireGlobalControls();
  wireKeyboard();
  // open first unverified, else first clip
  const first = state.clips.find((c) => c.label_status !== "verified") || state.clips[0];
  if (first) openClip(first.clip_id);
}

async function loadClips() {
  const data = await (await fetch("/api/clips")).json();
  state.clips = data.clips;
  state.total = data.total;
  state.verified = data.verified;
  renderClipList();
  updateProgress();
}

async function rescan() {
  const btn = $("#btnRescan");
  btn.disabled = true; btn.textContent = "⟳ scanning…";
  try {
    const r = await (await fetch("/api/rescan", { method: "POST" })).json();
    await loadClips();
    btn.textContent = `⟳ Rescan`;
    const parts = [];
    if (r.added && r.added.length) parts.push(`added ${r.added.length} new`);
    if (r.pruned && r.pruned.length) parts.push(`removed ${r.pruned.length} deleted-video label(s)`);
    const msg = parts.length
      ? `Rescan: ${parts.join(", ")}. Now ${r.total} total.`
      : `No changes. ${r.total} total.`;
    $("#progress").textContent = msg;
    setTimeout(updateProgress, 4000);
  } finally {
    btn.disabled = false;
  }
}

function updateProgress() {
  state.verified = state.clips.filter((c) => c.label_status === "verified").length;
  $("#progress").textContent = `${state.verified} / ${state.total} verified`;
}

function renderClipList() {
  const ul = $("#clipItems");
  ul.innerHTML = "";
  state.clips.forEach((c, i) => {
    const li = document.createElement("li");
    li.dataset.id = c.clip_id;
    if (c.clip_id === state.curId) li.classList.add("active");
    li.innerHTML = `<span class="dot ${c.label_status}"></span><span>${c.filename || c.clip_id}</span>`;
    li.onclick = () => openClip(c.clip_id);
    ul.appendChild(li);
  });
}

// ---------------------------------------------------------------- open a clip
async function openClip(clipId) {
  flushSave(); // persist any pending edits on the previous clip
  const data = await (await fetch(`/api/clip/${clipId}`)).json();
  state.curId = clipId;
  state.label = data.label;
  state.segs = data.rep_segments || [];
  state.duration = data.duration_s || 0;
  state.activeRep = -1;
  state.loopRep = false;
  $("#btnLoopRep").classList.remove("on");

  // seed reps from auto segments if this clip has none yet
  if ((!state.label.reps || state.label.reps.length === 0) && state.segs.length) {
    state.label.reps = state.segs.map((s, i) => ({
      rep_index: i + 1, start_t: s.start_t, end_t: s.end_t,
      form_band: null, faults: [], note: "",
    }));
  }
  $("#repSource").textContent = state.segs.length ? "auto — adjust" : "manual";

  video.src = `/media/${clipId}`;
  $("#clipLabel").textContent = state.label.video || clipId;
  renderClipList();
  renderAll();
}

function renderAll() {
  renderMeta();
  renderClipBand();
  renderRepTabs();
  renderRepEditor();
  renderRepMarkers();
  $("#clipNote").value = state.label.note || "";
  $("#saveState").textContent = "saved";
}

// ---------------------------------------------------------------- metadata
function buildMetaDropdowns() {
  const fill = (sel, vals) => {
    sel.innerHTML = vals.map((v) => `<option value="${v}">${v}</option>`).join("");
  };
  fill($("#m_camera_view"), state.tax.enums.camera_view);
  fill($("#m_clothing_fit"), state.tax.enums.clothing_fit);
  fill($("#m_variant"), state.tax.enums.variant);
  ["#m_camera_view", "#m_clothing_fit", "#m_variant"].forEach((id) =>
    $(id).addEventListener("change", () => { readMeta(); scheduleSave(); }));
  $("#m_lifter_id").addEventListener("input", () => { readMeta(); scheduleSave(); });
  $("#m_true_reps").addEventListener("input", () => { readMeta(); scheduleSave(); });
  $("#m_scoreable").addEventListener("change", () => { readMeta(); scheduleSave(); });
  $("#clipNote").addEventListener("input", () => { state.label.note = $("#clipNote").value; scheduleSave(); });
}

function renderMeta() {
  $("#m_camera_view").value = state.label.camera_view;
  $("#m_clothing_fit").value = state.label.clothing_fit;
  $("#m_variant").value = state.label.variant;
  $("#m_lifter_id").value = state.label.lifter_id || "";
  $("#m_true_reps").value = state.label.true_reps || 0;
  $("#m_scoreable").checked = !!state.label.scoreable;
}

function readMeta() {
  state.label.camera_view = $("#m_camera_view").value;
  state.label.clothing_fit = $("#m_clothing_fit").value;
  state.label.variant = $("#m_variant").value;
  state.label.lifter_id = $("#m_lifter_id").value;
  state.label.true_reps = parseInt($("#m_true_reps").value || "0", 10);
  state.label.scoreable = $("#m_scoreable").checked;
}

// ---------------------------------------------------------------- form bands
function buildClipBand() {
  const row = $("#clipBand");
  row.innerHTML = "";
  state.tax.form_bands.forEach((b) => {
    const btn = document.createElement("button");
    btn.textContent = b; btn.className = `b${b}`; btn.dataset.band = b;
    btn.onclick = () => { state.label.form_band = b; renderClipBand(); scheduleSave(); };
    row.appendChild(btn);
  });
}
function renderClipBand() {
  $$("#clipBand button").forEach((btn) =>
    btn.classList.toggle("sel", Number(btn.dataset.band) === state.label.form_band));
}

// ---------------------------------------------------------------- faults rendering
// Builds a category-grouped fault UI bound to a fault-array getter. Faults are per-rep
// only (the clip "overall" panel has no faults), so every fault in the taxonomy is shown.
function buildFaultUI(container, getArr) {
  container.innerHTML = "";
  state.tax.categories.forEach((cat) => {
    const shown = state.tax.faults.filter((f) => f.category === cat);
    if (!shown.length) return;
    const wrap = document.createElement("div");
    wrap.className = "fault-cat";
    wrap.innerHTML = `<div class="cat-name">${cat.replace("_", " ")}</div>`;
    shown.forEach((f) => wrap.appendChild(faultItem(f, getArr, container)));
    container.appendChild(wrap);
  });
}

function faultItem(f, getArr, container) {
  const item = document.createElement("div");
  item.className = "fault-item";
  const cbId = `cb_${container.id}_${f.id}`;
  const line = document.createElement("div");
  line.className = "fault-line";
  line.innerHTML =
    `<input type="checkbox" id="${cbId}" /><label for="${cbId}">${f.label}</label>`;
  item.appendChild(line);

  const extra = document.createElement("div");
  extra.className = "fault-extra hidden";
  // severity segmented control
  if (f.severity) extra.appendChild(segmented("severity", state.tax.enums.severity, "mild"));
  // line_onset for hip_sag / hip_pike
  if (f.needs_onset) extra.appendChild(segmented("line_onset", state.tax.enums.line_onset, "under_load_only"));
  // knee_action for knees_down (pulls them back up vs leaves them until he goes up)
  if (f.needs_knee_action) extra.appendChild(segmented("knee_action", state.tax.enums.knee_action, "pulled_back_up"));
  item.appendChild(extra);

  const cb = $("#" + CSS.escape(cbId), item);
  const refresh = () => {
    const arr = getArr();
    const cur = arr.find((x) => x.id === f.id);
    cb.checked = !!cur;
    extra.classList.toggle("hidden", !cur || (!f.severity && !f.needs_onset && !f.needs_knee_action));
    if (cur) {
      if (f.severity) setSeg(extra, "severity", cur.severity || "mild");
      if (f.needs_onset) setSeg(extra, "line_onset", cur.line_onset || "under_load_only");
      if (f.needs_knee_action) setSeg(extra, "knee_action", cur.knee_action || "pulled_back_up");
    }
  };
  item._refresh = refresh;

  cb.onchange = () => {
    const arr = getArr();
    if (cb.checked) {
      const obj = { id: f.id };
      if (f.severity) obj.severity = getSeg(extra, "severity") || "mild";
      if (f.needs_onset) obj.line_onset = getSeg(extra, "line_onset") || "under_load_only";
      if (f.needs_knee_action) obj.knee_action = getSeg(extra, "knee_action") || "pulled_back_up";
      arr.push(obj);
    } else {
      const i = arr.findIndex((x) => x.id === f.id);
      if (i >= 0) arr.splice(i, 1);
    }
    refresh();
    scheduleSave();
  };
  extra.addEventListener("click", () => {
    const arr = getArr();
    const cur = arr.find((x) => x.id === f.id);
    if (!cur) return;
    if (f.severity) cur.severity = getSeg(extra, "severity");
    if (f.needs_onset) cur.line_onset = getSeg(extra, "line_onset");
    if (f.needs_knee_action) cur.knee_action = getSeg(extra, "knee_action");
    scheduleSave();
  });
  return item;
}

function segmented(kind, values, def) {
  const seg = document.createElement("span");
  seg.className = "seg"; seg.dataset.kind = kind;
  const labels = { line_onset: "onset:", knee_action: "knees:" };
  const lbl = document.createElement("span");
  lbl.className = "muted"; lbl.textContent = labels[kind] || "";
  const wrap = document.createElement("label");
  if (labels[kind]) wrap.appendChild(lbl);
  values.forEach((v) => {
    const b = document.createElement("button");
    b.type = "button"; b.dataset.val = v; b.textContent = v.replace(/_/g, " ");
    if (v === def) b.classList.add("sel");
    b.onclick = (e) => {
      e.preventDefault();
      $$("button", seg).forEach((x) => x.classList.toggle("sel", x === b));
    };
    seg.appendChild(b);
  });
  wrap.appendChild(seg);
  return wrap;
}
function getSeg(scope, kind) {
  const sel = $(`.seg[data-kind="${kind}"] button.sel`, scope);
  return sel ? sel.dataset.val : null;
}
function setSeg(scope, kind, val) {
  $$(`.seg[data-kind="${kind}"] button`, scope).forEach((b) =>
    b.classList.toggle("sel", b.dataset.val === val));
}

// ---------------------------------------------------------------- reps
function renderRepTabs() {
  const tabs = $("#repTabs");
  tabs.innerHTML = "";
  (state.label.reps || []).forEach((rep, i) => {
    const t = document.createElement("div");
    t.className = "rep-tab" + (i === state.activeRep ? " active" : "");
    const band = rep.form_band ? `<span class="rb b${rep.form_band}">${rep.form_band}</span>` : `<span class="rb muted">–</span>`;
    t.innerHTML = `R${rep.rep_index} ${band}`;
    t.onclick = () => selectRep(i);
    tabs.appendChild(t);
  });
}

function selectRep(i) {
  state.activeRep = i;
  const rep = state.label.reps[i];
  if (rep && isFinite(rep.start_t)) seekTo(rep.start_t);
  renderRepTabs();
  renderRepEditor();
  renderRepMarkers();
}

function renderRepEditor() {
  const ed = $("#repEditor");
  const i = state.activeRep;
  if (i < 0 || !state.label.reps[i]) { ed.classList.add("hidden"); return; }
  ed.classList.remove("hidden");
  const rep = state.label.reps[i];
  ed.innerHTML = `
    <div class="field"><label>Rep ${rep.rep_index} form band</label>
      <div class="band-row" id="repBand"></div></div>
    <div class="nudge">
      <span class="muted">window:</span>
      <span id="repWin" class="timecode"></span>
      <button id="nudgeStart" title="Set start to playhead ([">[ start</button>
      <button id="nudgeEnd" title="Set end to playhead (]">end ]</button>
      <button id="repLoopBtn" class="small">loop</button>
      <button id="delRep" class="small">delete rep</button>
    </div>
    <div class="field"><label>Rep faults</label><div id="repFaults" class="faults"></div></div>
    <div class="field"><label>Rep note</label><textarea id="repNote" rows="2"></textarea></div>
  `;
  // band — update model + highlight only; do NOT rebuild the editor (that would wipe
  // the fault checkboxes the user just ticked).
  const row = $("#repBand", ed);
  state.tax.form_bands.forEach((b) => {
    const btn = document.createElement("button");
    btn.textContent = b; btn.className = `b${b}` + (rep.form_band === b ? " sel" : "");
    btn.dataset.band = b;
    btn.onclick = () => setRepBand(b);
    row.appendChild(btn);
  });
  // faults (all faults, per-rep)
  const fc = $("#repFaults", ed);
  buildFaultUI(fc, () => rep.faults);
  $$(".fault-item", fc).forEach((it) => it._refresh && it._refresh());
  // window + nudges
  const updWin = () => { $("#repWin", ed).textContent = `${rep.start_t.toFixed(2)} – ${rep.end_t.toFixed(2)}s`; };
  updWin();
  $("#nudgeStart", ed).onclick = () => { rep.start_t = round3(video.currentTime); updWin(); renderRepMarkers(); scheduleSave(); };
  $("#nudgeEnd", ed).onclick = () => { rep.end_t = round3(video.currentTime); updWin(); renderRepMarkers(); scheduleSave(); };
  $("#repLoopBtn", ed).onclick = () => toggleLoop(true);
  $("#delRep", ed).onclick = () => deleteRep(i);
  const note = $("#repNote", ed);
  note.value = rep.note || "";
  note.oninput = () => { rep.note = note.value; scheduleSave(); };
}

function addRep() {
  const t = round3(video.currentTime);
  const reps = state.label.reps;
  reps.push({ rep_index: reps.length + 1, start_t: t, end_t: Math.min(t + 1.5, state.duration || t + 1.5), form_band: null, faults: [], note: "" });
  reindexReps();
  state.activeRep = reps.length - 1;
  renderRepTabs(); renderRepEditor(); renderRepMarkers(); scheduleSave();
}
function deleteRep(i) {
  state.label.reps.splice(i, 1);
  reindexReps();
  state.activeRep = Math.min(i, state.label.reps.length - 1);
  renderRepTabs(); renderRepEditor(); renderRepMarkers(); scheduleSave();
}
function reindexReps() {
  state.label.reps.sort((a, b) => a.start_t - b.start_t);
  state.label.reps.forEach((r, i) => (r.rep_index = i + 1));
}

// ---------------------------------------------------------------- markers + scrub
function renderRepMarkers() {
  const box = $("#repMarkers");
  box.innerHTML = "";
  const dur = state.duration || video.duration || 0;
  if (!dur) return;
  (state.label.reps || []).forEach((rep, i) => {
    const m = document.createElement("div");
    m.className = "rep-marker" + (i === state.activeRep ? " active" : "");
    m.style.left = (100 * rep.start_t / dur) + "%";
    m.style.width = Math.max(0.5, 100 * (rep.end_t - rep.start_t) / dur) + "%";
    m.title = `R${rep.rep_index}`;
    m.onclick = () => selectRep(i);
    box.appendChild(m);
  });
}

// ---------------------------------------------------------------- player
function wireGlobalControls() {
  $("#btnPlay").onclick = togglePlay;
  $$("button.frame").forEach((b) => (b.onclick = () => frameStep(parseInt(b.dataset.step, 10))));
  $("#speed").onchange = (e) => (video.playbackRate = parseFloat(e.target.value));
  $("#btnLoopRep").onclick = () => toggleLoop();
  $("#seek").oninput = (e) => {
    const dur = state.duration || video.duration || 0;
    seekTo((e.target.value / 1000) * dur);
  };
  $("#btnAddRep").onclick = addRep;
  $("#btnVerify").onclick = markVerified;
  $("#btnPrev").onclick = () => stepClip(-1);
  $("#btnNext").onclick = () => stepClip(1);
  $("#btnNextUnlabeled").onclick = nextUnlabeled;
  $("#btnRescan").onclick = rescan;
  $("#btnExport").onclick = () => window.open("/api/export", "_blank");
  $("#btnHelp").onclick = () => $("#help").classList.toggle("hidden");
  $("#btnHelpClose").onclick = () => $("#help").classList.add("hidden");

  video.addEventListener("loadedmetadata", () => {
    if (!state.duration) state.duration = video.duration;
    renderRepMarkers();
  });
  video.addEventListener("timeupdate", onTime);
  video.addEventListener("play", () => ($("#btnPlay").textContent = "❚❚"));
  video.addEventListener("pause", () => ($("#btnPlay").textContent = "▶"));
}

function onTime() {
  const dur = state.duration || video.duration || 0;
  if (dur) $("#seek").value = Math.round((video.currentTime / dur) * 1000);
  $("#timecode").textContent = `${video.currentTime.toFixed(2)} / ${dur.toFixed(2)}`;
  if (state.loopRep && state.activeRep >= 0) {
    const rep = state.label.reps[state.activeRep];
    if (rep && (video.currentTime >= rep.end_t || video.currentTime < rep.start_t - 0.05)) {
      video.currentTime = rep.start_t;
    }
  }
}
function togglePlay() { video.paused ? video.play() : video.pause(); }
function seekTo(t) { video.currentTime = Math.max(0, Math.min(t, state.duration || video.duration || t)); }
function frameStep(dir) { video.pause(); seekTo(video.currentTime + dir / state.fps); }
function toggleLoop(forceOn) {
  state.loopRep = forceOn ? true : !state.loopRep;
  $("#btnLoopRep").classList.toggle("on", state.loopRep);
  if (state.loopRep && state.activeRep >= 0) {
    seekTo(state.label.reps[state.activeRep].start_t);
    video.play();
  }
}

// ---------------------------------------------------------------- save
function scheduleSave() {
  $("#saveState").textContent = "saving…";
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(flushSave, 400);
}
async function flushSave() {
  clearTimeout(state.saveTimer);
  if (!state.label || !state.curId) return;
  readMeta();
  const body = JSON.stringify(state.label);
  const id = state.curId;
  try {
    const r = await fetch(`/api/label/${id}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body,
    });
    const data = await r.json();
    if (data.ok) {
      // Keep the LOCAL state.label as the single source of truth — do NOT reassign it
      // to the server copy, or the rep editor's element references go stale and the next
      // edit (e.g. ticking a fault) gets lost. Only sync the derived compat field, and
      // only if we're still on the same clip.
      if (state.curId === id) state.label.faults_present = data.label.faults_present;
      $("#saveState").textContent = "saved";
      bumpStatus(id, data.label.label_status);
    }
  } catch (e) {
    $("#saveState").textContent = "save failed!";
  }
}
function bumpStatus(id, status) {
  const c = state.clips.find((x) => x.clip_id === id);
  if (c && c.label_status !== status) {
    c.label_status = status;
    renderClipList(); updateProgress();
  } else if (c && status === "in_progress" && c.label_status === "todo") {
    c.label_status = status; renderClipList(); updateProgress();
  }
}

async function markVerified() {
  state.label.label_status = "verified";
  await flushSave();
  bumpStatus(state.curId, "verified");
  nextUnlabeled();
}

// ---------------------------------------------------------------- nav
function curIndex() { return state.clips.findIndex((c) => c.clip_id === state.curId); }
function stepClip(d) {
  const i = curIndex();
  const n = i + d;
  if (n >= 0 && n < state.clips.length) openClip(state.clips[n].clip_id);
}
function nextUnlabeled() {
  const i = curIndex();
  for (let k = 1; k <= state.clips.length; k++) {
    const c = state.clips[(i + k) % state.clips.length];
    if (c.label_status !== "verified") { openClip(c.clip_id); return; }
  }
}

// ---------------------------------------------------------------- keyboard
function wireKeyboard() {
  document.addEventListener("keydown", (e) => {
    const tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") {
      if (e.key === "Escape") e.target.blur();
      return;
    }
    switch (e.key) {
      case " ": e.preventDefault(); togglePlay(); break;
      case "ArrowLeft": e.preventDefault(); frameStep(-1); break;
      case "ArrowRight": e.preventDefault(); frameStep(1); break;
      case "1": case "2": case "3": case "4": case "5": setGrade(parseInt(e.key, 10)); break;
      case "j": selectRep(Math.min((state.activeRep < 0 ? -1 : state.activeRep) + 1, state.label.reps.length - 1)); break;
      case "k": selectRep(Math.max((state.activeRep <= 0 ? 1 : state.activeRep) - 1, 0)); break;
      case "l": toggleLoop(); break;
      case "[": nudgeActive("start"); break;
      case "]": nudgeActive("end"); break;
      case "n": stepClip(1); break;
      case "p": stepClip(-1); break;
      case "v": markVerified(); break;
      case "?": $("#help").classList.toggle("hidden"); break;
    }
  });
}
function setGrade(b) {
  if (state.activeRep >= 0 && state.label.reps[state.activeRep]) {
    setRepBand(b);
  } else {
    state.label.form_band = b; renderClipBand(); scheduleSave();
  }
}
// Set the active rep's band by updating the model + button highlight only — never
// rebuild the rep editor, so ticked fault checkboxes are preserved.
function setRepBand(b) {
  const rep = state.label.reps[state.activeRep];
  if (!rep) return;
  rep.form_band = b;
  $$("#repBand button", $("#repEditor")).forEach((x) =>
    x.classList.toggle("sel", Number(x.dataset.band) === b));
  renderRepTabs();
  scheduleSave();
}
function updateRepWin() {
  const rep = state.label.reps[state.activeRep];
  const el = $("#repWin");
  if (rep && el) el.textContent = `${rep.start_t.toFixed(2)} – ${rep.end_t.toFixed(2)}s`;
}
function nudgeActive(which) {
  if (state.activeRep < 0) return;
  const rep = state.label.reps[state.activeRep];
  if (which === "start") rep.start_t = round3(video.currentTime);
  else rep.end_t = round3(video.currentTime);
  updateRepWin(); renderRepMarkers(); scheduleSave();
}

const round3 = (x) => Math.round(x * 1000) / 1000;

window.addEventListener("beforeunload", flushSave);
boot();
