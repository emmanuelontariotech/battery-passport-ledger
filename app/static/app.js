"use strict";

const state = {
  overview: null,
  batteries: [],
  participants: [],
  actorId: null,
  selectedBatteryId: null,
  passport: null,
  blocks: [],
  currentView: "overview",
};

const views = ["overview", "registry", "register", "passport", "event", "verify", "blocks", "security"];
const lifecycleStates = ["REGISTERED", "INSTALLED", "RETIRED", "REPURPOSED", "RECYCLED"];
const eventRules = {
  INSTALLED: ["Vehicle manufacturer · current custodian", "Valid only after REGISTERED. The selected vehicle manufacturer must currently hold custody."],
  SERVICED: ["Service provider", "Valid while INSTALLED or REPURPOSED. Adds service evidence without changing the lifecycle state."],
  TRANSFERRED: ["Current custodian", "The active organization must hold custody, and the receiving organization must be different."],
  RETIRED: ["Fleet operator", "Valid only while INSTALLED. Moves the passport to RETIRED."],
  CONDITION_REPORTED: ["Independent auditor", "Valid while INSTALLED, RETIRED, or REPURPOSED. Adds an independent condition report."],
  REPURPOSED: ["Recycler · current custodian", "Valid only while RETIRED. Moves the passport to REPURPOSED."],
  RECYCLED: ["Recycler · current custodian", "Valid while RETIRED or REPURPOSED. RECYCLED is a terminal lifecycle state."],
  CORRECTED: ["Original event organization", "References an earlier event and appends a correction without changing the historical record."],
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;"
  })[character]);
}

function shortHash(value, length = 16) {
  const text = String(value || "");
  return text.length > length ? `${text.slice(0, length)}…` : text;
}

function formatDate(value, includeTime = true) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("en-CA", {
    year: "numeric", month: "short", day: "2-digit",
    ...(includeTime ? { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: "UTC" } : { timeZone: "UTC" }),
  }).format(date).replace(",", includeTime ? " · " : "");
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  let payload;
  try { payload = await response.json(); }
  catch { payload = { error: `Server returned HTTP ${response.status}` }; }
  if (!response.ok) {
    const error = new Error(payload.error || `Request failed with HTTP ${response.status}`);
    error.code = payload.code;
    error.status = response.status;
    throw error;
  }
  return payload;
}

function actor() {
  return state.participants.find(item => item.organization_id === state.actorId) || null;
}

function organizationName(id) {
  return state.participants.find(item => item.organization_id === id)?.organization_name || id;
}

function toast(title, message, isError = false) {
  const region = document.getElementById("toast-region");
  const item = document.createElement("div");
  item.className = `toast${isError ? " error" : ""}`;
  item.setAttribute("role", isError ? "alert" : "status");
  item.innerHTML = `<svg><use href="#${isError ? "i-close" : "i-check"}"></use></svg><div><strong>${escapeHtml(title)}</strong><p>${escapeHtml(message)}</p></div><button type="button" aria-label="Dismiss notification"><svg><use href="#i-close"></use></svg></button>`;
  item.querySelector("button").addEventListener("click", () => item.remove());
  region.append(item);
  window.setTimeout(() => item.remove(), isError ? 9000 : 5500);
}

function showView(viewName) {
  if (!views.includes(viewName)) viewName = "overview";
  state.currentView = viewName;
  for (const view of views) {
    const section = document.getElementById(`view-${view}`);
    const active = view === viewName;
    section.hidden = !active;
    section.classList.toggle("active", active);
  }
  document.querySelectorAll(".nav-item").forEach(item => {
    const target = item.dataset.viewTarget;
    item.classList.toggle("active", target === viewName || (viewName === "register" && target === "registry"));
    if (item.classList.contains("active")) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  });
  history.replaceState(null, "", `${location.search}#${viewName}`);
  window.scrollTo({ top: 0, behavior: "instant" });
  if (viewName === "blocks") loadBlocks();
  if (viewName === "verify" && state.selectedBatteryId) loadVerifyEvents(state.selectedBatteryId);
  document.getElementById("main-content").focus({ preventScroll: true });
}

function setBusy(form, busy, label) {
  const button = form.querySelector('button[type="submit"]');
  if (!button) return;
  if (busy) {
    button.dataset.original = button.innerHTML;
    button.textContent = label || "Working…";
    button.disabled = true;
    form.setAttribute("aria-busy", "true");
  } else {
    button.innerHTML = button.dataset.original || button.innerHTML;
    button.disabled = false;
    form.removeAttribute("aria-busy");
  }
}

function stateBadge(value) {
  return `<span class="state-badge" data-state="${escapeHtml(value)}">${escapeHtml(value)}</span>`;
}

function renderActors() {
  const select = document.getElementById("actor-select");
  const existing = state.actorId || localStorage.getItem("battery-passport-actor");
  select.innerHTML = state.participants.map(item => `<option value="${escapeHtml(item.organization_id)}">${escapeHtml(item.organization_name)} · ${escapeHtml(item.role.replaceAll("_", " "))}</option>`).join("");
  state.actorId = state.participants.some(item => item.organization_id === existing)
    ? existing
    : state.participants.find(item => item.role === "MANUFACTURER")?.organization_id;
  select.value = state.actorId;
  renderSigner();
}

function renderSigner() {
  const current = actor();
  if (!current) return;
  const markup = `<strong>${escapeHtml(current.organization_name)}</strong><span>${escapeHtml(current.role.replaceAll("_", " "))}</span><code>${escapeHtml(current.signer_certificate_id)}</code>`;
  document.querySelectorAll("[data-signer-summary]").forEach(element => { element.innerHTML = markup; });
  document.getElementById("context-signer").innerHTML = markup;
}

function renderOverview() {
  const status = state.overview.status;
  document.getElementById("metric-batteries").textContent = state.batteries.length;
  document.getElementById("metric-events").textContent = status.event_count;
  document.getElementById("metric-blocks").textContent = status.block_count;
  document.getElementById("metric-integrity").textContent = status.valid ? "VALID" : "INVALID";
  document.getElementById("metric-integrity").style.color = status.valid ? "var(--mint)" : "var(--red)";
  document.getElementById("metric-hash").textContent = `tip ${shortHash(status.latest_block_hash, 20)}`;
  document.getElementById("topbar-network").textContent = status.valid ? "LEDGER ONLINE" : "INTEGRITY ALERT";
  document.querySelector(".live-indicator .status-dot").classList.toggle("invalid", !status.valid);

  document.getElementById("recent-blocks").innerHTML = state.overview.recent_blocks.map(block => {
    const event = block.events[0];
    return `<div class="feed-row"><span class="feed-index">#${String(block.index).padStart(3, "0")}</span><div><strong>${escapeHtml(block.index === 0 ? "Genesis block" : event.event_type.replaceAll("_", " "))}</strong><code>${escapeHtml(shortHash(block.hash, 30))}</code></div><time>${escapeHtml(formatDate(block.timestamp))}</time></div>`;
  }).join("");

  const counts = Object.fromEntries(lifecycleStates.map(value => [value, state.batteries.filter(item => item.lifecycle_state === value).length]));
  document.getElementById("lifecycle-distribution").innerHTML = lifecycleStates.map(value => {
    const percent = state.batteries.length ? Math.round(counts[value] / state.batteries.length * 100) : 0;
    return `<div class="distribution-item"><div><span>${value}</span><strong>${counts[value]}</strong></div><div class="distribution-track"><span style="width:${percent}%"></span></div></div>`;
  }).join("");

  document.getElementById("overview-batteries").innerHTML = state.batteries.slice(0, 5).map(battery => `<tr><td><span class="cell-title">${escapeHtml(battery.battery_id)}</span></td><td><strong>${escapeHtml(battery.model)}</strong><span class="cell-subtitle">${escapeHtml(battery.chemistry)}</span></td><td>${escapeHtml(battery.current_custodian_name)}</td><td>${stateBadge(battery.lifecycle_state)}</td><td>${battery.event_count}</td><td><button class="table-action" data-open-battery="${escapeHtml(battery.battery_id)}">Passport</button></td></tr>`).join("");
}

function renderRegistry() {
  const query = document.getElementById("registry-search").value.trim().toLowerCase();
  const lifecycle = document.getElementById("state-filter").value;
  const filtered = state.batteries.filter(battery => {
    const haystack = `${battery.battery_id} ${battery.model} ${battery.chemistry} ${battery.current_custodian_name}`.toLowerCase();
    return (!query || haystack.includes(query)) && (!lifecycle || battery.lifecycle_state === lifecycle);
  });
  document.getElementById("registry-count").textContent = `${filtered.length} of ${state.batteries.length} records`;
  document.getElementById("registry-batteries").innerHTML = filtered.map(battery => `<tr><td><span class="cell-title">${escapeHtml(battery.battery_id)}</span></td><td><strong>${escapeHtml(battery.model)}</strong></td><td>${escapeHtml(battery.chemistry)}</td><td>${battery.nominal_capacity_kwh} kWh</td><td>${escapeHtml(battery.current_custodian_name)}</td><td>${stateBadge(battery.lifecycle_state)}</td><td><span class="cell-subtitle">${escapeHtml(formatDate(battery.updated_at))}</span></td><td><button class="table-action" data-open-battery="${escapeHtml(battery.battery_id)}">Open</button></td></tr>`).join("");
  document.getElementById("registry-empty").hidden = filtered.length > 0;
  document.querySelector(".registry-table").hidden = filtered.length === 0;
}

function renderParticipants() {
  document.getElementById("participant-count").textContent = `${state.participants.length} accounts`;
  document.getElementById("participant-list").innerHTML = state.participants.map(item => `<tr><td><strong>${escapeHtml(item.organization_name)}</strong><span class="cell-subtitle">${escapeHtml(item.organization_id)}</span></td><td>${escapeHtml(state.overview.role_labels[item.role] || item.role)}</td><td class="certificate-cell">${escapeHtml(item.signer_certificate_id)}</td><td><span class="verification-badge"><svg><use href="#i-check"></use></svg>${item.active ? "ACTIVE" : "REVOKED"}</span></td></tr>`).join("");
}

function renderContext() {
  const status = state.overview.status;
  document.getElementById("gauge-blocks").textContent = status.block_count;
  document.getElementById("context-integrity").textContent = status.valid ? "Ledger valid" : "Integrity failure";
  document.getElementById("context-integrity").style.color = status.valid ? "var(--mint)" : "var(--red)";
  document.getElementById("gauge-value").style.stroke = status.valid ? "var(--mint)" : "var(--red)";
  document.getElementById("gauge-value").style.strokeDashoffset = status.valid ? "0" : "113.1";
}

function detailLabel(key) {
  const labels = {
    new_custodian_id: "Receiving organization",
    state_of_health_percent: "State of health (%)",
    asset_reference: "Vehicle / asset",
    evidence_filename: "Evidence filename",
    manufacture_date: "Manufacture date",
    nominal_capacity_kwh: "Nominal capacity (kWh)",
  };
  return labels[key] || key.replaceAll("_", " ").replace(/\b\w/g, character => character.toUpperCase());
}

function renderEventDetails(details) {
  const entries = Object.entries(details || {}).filter(([key]) => !["model", "chemistry", "nominal_capacity_kwh", "manufacture_date"].includes(key));
  if (!entries.length) return "";
  return `<div class="event-details">${entries.map(([key, value]) => `<div><strong>${escapeHtml(detailLabel(key))}:</strong> ${escapeHtml(key === "new_custodian_id" ? organizationName(value) : value)}</div>`).join("")}</div>`;
}

function renderPassport() {
  const passport = state.passport;
  const empty = document.getElementById("passport-empty");
  const content = document.getElementById("passport-content");
  if (!passport) {
    empty.hidden = false;
    content.hidden = true;
    return;
  }
  const battery = passport.battery;
  empty.hidden = true;
  content.hidden = false;
  document.getElementById("passport-search").value = battery.battery_id;
  document.getElementById("passport-battery-id").textContent = battery.battery_id;
  document.getElementById("passport-model").textContent = `${battery.model} · ${battery.nominal_capacity_kwh} kWh`;
  document.getElementById("passport-state").textContent = battery.lifecycle_state;
  document.getElementById("passport-state").dataset.state = battery.lifecycle_state;
  document.getElementById("passport-custodian").textContent = battery.current_custodian_name;
  document.getElementById("passport-chemistry").textContent = `${battery.chemistry} · ${battery.nominal_capacity_kwh} kWh`;
  document.getElementById("passport-manufacturer").textContent = battery.manufacturer_name;
  document.getElementById("passport-date").textContent = battery.manufacture_date;
  document.getElementById("passport-qr").src = `/api/batteries/${encodeURIComponent(battery.battery_id)}/qr.svg?ts=${Date.now()}`;
  document.getElementById("passport-event-count").textContent = `${passport.events.length} signed events`;

  document.getElementById("passport-timeline").innerHTML = passport.events.map(event => `<li class="timeline-event"><span class="timeline-marker" aria-hidden="true"></span><article><div class="timeline-event-header"><h3>${escapeHtml(event.event_label)}</h3><time>${escapeHtml(formatDate(event.event_timestamp))}</time></div><p class="timeline-event-meta">${escapeHtml(event.organization_name)} · Block #${event.block_index} · ${escapeHtml(event.verification_status)}</p><div class="event-data-grid"><div><span>Event ID</span><code>${escapeHtml(event.event_id)}</code></div><div><span>Signer certificate</span><code>${escapeHtml(event.signer_certificate_id)}</code></div><div><span>Document SHA-256</span><code title="${escapeHtml(event.document_hash)}">${escapeHtml(event.document_hash)}</code></div><div><span>Block hash</span><code title="${escapeHtml(event.block_hash)}">${escapeHtml(event.block_hash)}</code></div><div><span>Off-chain reference</span><code title="${escapeHtml(event.off_chain_reference)}">${escapeHtml(event.off_chain_reference)}</code></div><div><span>Previous event</span><code>${escapeHtml(event.previous_event_id || "None — genesis event")}</code></div></div>${renderEventDetails(event.details)}<div class="event-actions"><button class="secondary-button" data-verify-event="${escapeHtml(event.event_id)}" data-battery-id="${escapeHtml(event.battery_id)}">Verify evidence</button>${event.event_type !== "CORRECTED" ? `<button class="text-button" data-correct-event="${escapeHtml(event.event_id)}" data-battery-id="${escapeHtml(event.battery_id)}">Append correction</button>` : ""}</div></article></li>`).join("");
  updateTimelineProgress();
}

async function loadPassport(batteryId, activate = true) {
  try {
    const normalized = batteryId.trim().toUpperCase();
    state.passport = await api(`/api/batteries/${encodeURIComponent(normalized)}`);
    state.selectedBatteryId = normalized;
    document.getElementById("event-battery-id").value = normalized;
    renderPassport();
    if (activate) showView("passport");
    return state.passport;
  } catch (error) {
    toast("Passport unavailable", error.message, true);
    throw error;
  }
}

function updateTimelineProgress() {
  const scroller = document.getElementById("timeline-scroll");
  const distance = scroller.scrollHeight - scroller.clientHeight;
  const percent = distance > 0 ? scroller.scrollTop / distance * 100 : 0;
  scroller.style.setProperty("--timeline-position", `${Math.max(0, Math.min(100, percent))}%`);
}

function populateBatterySelects() {
  const options = state.batteries.map(item => `<option value="${escapeHtml(item.battery_id)}">${escapeHtml(item.battery_id)} · ${escapeHtml(item.lifecycle_state)}</option>`).join("");
  for (const id of ["event-battery-id", "verify-battery-id"]) {
    const select = document.getElementById(id);
    const selected = state.selectedBatteryId || select.value;
    select.innerHTML = `<option value="">Select battery</option>${options}`;
    if (state.batteries.some(item => item.battery_id === selected)) select.value = selected;
  }
  const target = document.getElementById("new-custodian-id");
  target.innerHTML = `<option value="">Select receiving organization</option>${state.participants.filter(item => !["PUBLIC_VIEWER", "AUDITOR"].includes(item.role)).map(item => `<option value="${escapeHtml(item.organization_id)}">${escapeHtml(item.organization_name)}</option>`).join("")}`;
  const stateFilter = document.getElementById("state-filter");
  const selectedState = stateFilter.value;
  stateFilter.innerHTML = `<option value="">All states</option>${lifecycleStates.map(value => `<option>${value}</option>`).join("")}`;
  stateFilter.value = selectedState;
}

async function loadVerifyEvents(batteryId, preferredEventId = null) {
  const eventSelect = document.getElementById("verify-event-id");
  if (!batteryId) {
    eventSelect.innerHTML = "<option value=''>Select battery first</option>";
    return;
  }
  try {
    const passport = await api(`/api/batteries/${encodeURIComponent(batteryId)}`);
    eventSelect.innerHTML = passport.events.map(event => `<option value="${escapeHtml(event.event_id)}" data-hash="${escapeHtml(event.document_hash)}">#${event.block_index} · ${escapeHtml(event.event_label)} · ${escapeHtml(formatDate(event.event_timestamp))}</option>`).join("");
    if (preferredEventId && passport.events.some(event => event.event_id === preferredEventId)) eventSelect.value = preferredEventId;
    updateCommittedHash();
  } catch (error) {
    toast("Could not load events", error.message, true);
  }
}

function updateCommittedHash() {
  const select = document.getElementById("verify-event-id");
  const hash = select.selectedOptions[0]?.dataset.hash;
  document.querySelector("#committed-hash code").textContent = hash || "Select an event";
  document.querySelector("#committed-hash code").title = hash || "";
}

function renderBlocks() {
  document.getElementById("blocks-list").innerHTML = state.blocks.map(block => `<details class="block-item"><summary><span class="block-number">#${String(block.index).padStart(3, "0")}</span><div class="block-summary-hash"><strong>${block.index === 0 ? "Genesis block" : `${block.event_count} signed event`}</strong><code>${escapeHtml(block.hash)}</code></div><span>${escapeHtml(formatDate(block.timestamp))}</span><span>${block.event_count} EVT</span></summary><div class="block-detail"><div class="block-hashes"><div><span>PREVIOUS HASH</span><code>${escapeHtml(block.previous_hash)}</code></div><div><span>MERKLE ROOT</span><code>${escapeHtml(block.merkle_root)}</code></div><div><span>VALIDATOR SIGNATURE</span><code>${escapeHtml(block.validator_signature)}</code></div></div>${block.events.length ? block.events.map(event => `<div class="block-event-link"><span><strong>${escapeHtml(event.event_type.replaceAll("_", " "))}</strong><br><code>${escapeHtml(event.event_id)}</code></span><button data-open-battery="${escapeHtml(event.battery_id)}">Open ${escapeHtml(event.battery_id)} →</button></div>`).join("") : "<p class='micro-label'>EMPTY GENESIS BLOCK</p>"}</div></details>`).join("");
}

async function loadBlocks() {
  try {
    const result = await api("/api/blocks");
    state.blocks = result.blocks;
    renderBlocks();
  } catch (error) {
    toast("Block explorer unavailable", error.message, true);
  }
}

function renderValidation(status) {
  const banner = document.getElementById("validation-banner");
  banner.classList.toggle("invalid", !status.valid);
  banner.querySelector(".status-dot").classList.toggle("invalid", !status.valid);
  banner.querySelector("strong").textContent = status.valid ? "All cryptographic checks passed" : "Ledger integrity failure";
  banner.querySelector("p").textContent = status.valid
    ? `${status.block_count} blocks and ${status.event_count} event signatures verified; hash links and Merkle roots are consistent.`
    : status.errors.join(" ");
  document.getElementById("validation-latest-hash").textContent = shortHash(status.latest_block_hash, 24);
}

function updateEventFields() {
  const type = document.getElementById("event-type").value;
  const mapping = {
    "custody-target-field": type === "TRANSFERRED",
    "correction-target-field": type === "CORRECTED",
    "health-field": ["SERVICED", "CONDITION_REPORTED"].includes(type),
    "asset-field": type === "INSTALLED",
    "recommendation-field": type === "CONDITION_REPORTED",
  };
  for (const [id, visible] of Object.entries(mapping)) document.getElementById(id).hidden = !visible;
  document.getElementById("new-custodian-id").required = type === "TRANSFERRED";
  document.getElementById("corrects-event-id").required = type === "CORRECTED";
  const rule = eventRules[type];
  document.getElementById("event-rule-hint").innerHTML = rule
    ? `<svg><use href="#i-shield"></use></svg><p><strong>${escapeHtml(rule[0])}</strong>${escapeHtml(rule[1])}</p>`
    : `<svg><use href="#i-shield"></use></svg><p><strong>Select an event type</strong>Applicable role and lifecycle rules will appear here.</p>`;
}

async function refresh(notify = false) {
  const refreshButton = document.getElementById("refresh-button");
  refreshButton.classList.add("loading");
  try {
    state.overview = await api("/api/overview");
    state.batteries = state.overview.batteries;
    state.participants = state.overview.participants;
    renderActors();
    renderOverview();
    renderRegistry();
    renderParticipants();
    renderContext();
    renderValidation(state.overview.status);
    populateBatterySelects();
    if (state.currentView === "blocks") await loadBlocks();
    if (notify) toast("Ledger refreshed", "The latest battery passports and block status are loaded.");
  } catch (error) {
    toast("Unable to refresh ledger", error.message, true);
    throw error;
  } finally {
    refreshButton.classList.remove("loading");
  }
}

async function runValidation() {
  try {
    const status = await api("/api/validate");
    state.overview.status = status;
    renderValidation(status);
    renderContext();
    toast(status.valid ? "Ledger valid" : "Integrity failure", status.valid ? `${status.block_count} blocks passed hash, Merkle, certificate, and signature verification.` : status.errors.join(" "), !status.valid);
  } catch (error) {
    toast("Validation failed to run", error.message, true);
  }
}

function resetFileLabels(form) {
  form.querySelectorAll(".file-field").forEach(label => {
    label.classList.remove("has-file");
    const input = label.querySelector("input[type=file]");
    const original = label.querySelector("strong");
    if (input.id === "verify-document") original.textContent = "Choose document to test";
    else original.textContent = form.id === "register-form" ? "Choose production certificate" : "Choose supporting report";
  });
}

async function handleRegister(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  data.append("actor_id", state.actorId);
  setBusy(form, true, "Signing registration…");
  try {
    const result = await api("/api/batteries", { method: "POST", body: data });
    state.selectedBatteryId = result.battery.battery_id;
    form.reset();
    document.getElementById("register-reference").dataset.manual = "";
    resetFileLabels(form);
    await refresh();
    await loadPassport(result.battery.battery_id);
    toast("Battery registered", `${result.battery.battery_id} was signed and sealed in block #${result.events.at(-1).block_index}.`);
  } catch (error) {
    toast("Registration rejected", error.message, true);
  } finally {
    setBusy(form, false);
  }
}

async function handleEvent(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  const batteryId = data.get("battery_id");
  data.append("actor_id", state.actorId);
  setBusy(form, true, "Signing event…");
  try {
    const result = await api(`/api/batteries/${encodeURIComponent(batteryId)}/events`, { method: "POST", body: data });
    state.selectedBatteryId = result.battery.battery_id;
    form.reset();
    updateEventFields();
    resetFileLabels(form);
    await refresh();
    await loadPassport(result.battery.battery_id);
    const latest = result.events.at(-1);
    toast("Event sealed", `${latest.event_label} was added to ${result.battery.battery_id} in block #${latest.block_index}.`);
  } catch (error) {
    toast("Event rejected by contract rules", error.message, true);
  } finally {
    setBusy(form, false);
  }
}

function renderVerification(result) {
  const container = document.getElementById("verification-result");
  container.classList.remove("empty-result");
  container.classList.toggle("mismatch", !result.matches);
  container.innerHTML = `<div class="verification-outcome"><svg><use href="#${result.matches ? "i-check" : "i-close"}"></use></svg><div><h2>${result.matches ? "Evidence intact" : "Evidence mismatch"}</h2><p>${escapeHtml(result.message)}</p></div></div><div class="hash-comparison"><div><span>COMMITTED HASH · BLOCK #${result.block_index}</span><code>${escapeHtml(result.expected_hash)}</code></div><div class="actual-hash"><span>CALCULATED FROM SUPPLIED DOCUMENT</span><code>${escapeHtml(result.calculated_hash)}</code></div></div><div class="verification-metadata"><span>${escapeHtml(result.battery_id)}</span><span>${escapeHtml(result.event_type)}</span><span>${escapeHtml(result.event_id)}</span></div>`;
}

async function handleVerify(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const batteryId = document.getElementById("verify-battery-id").value;
  const data = new FormData();
  data.append("event_id", document.getElementById("verify-event-id").value);
  data.append("document", document.getElementById("verify-document").files[0]);
  setBusy(form, true, "Calculating SHA-256…");
  try {
    const result = await api(`/api/batteries/${encodeURIComponent(batteryId)}/verify`, { method: "POST", body: data });
    renderVerification(result);
    toast(result.matches ? "Document verified" : "Tampering detected", result.message, !result.matches);
  } catch (error) {
    toast("Verification could not complete", error.message, true);
  } finally {
    setBusy(form, false);
  }
}

function attachListeners() {
  document.querySelectorAll("[data-view-target]").forEach(button => button.addEventListener("click", () => showView(button.dataset.viewTarget)));
  document.addEventListener("click", event => {
    const open = event.target.closest("[data-open-battery]");
    if (open) loadPassport(open.dataset.openBattery).catch(() => {});
    const verify = event.target.closest("[data-verify-event]");
    if (verify) {
      state.selectedBatteryId = verify.dataset.batteryId;
      document.getElementById("verify-battery-id").value = verify.dataset.batteryId;
      showView("verify");
      loadVerifyEvents(verify.dataset.batteryId, verify.dataset.verifyEvent);
    }
    const correction = event.target.closest("[data-correct-event]");
    if (correction) {
      document.getElementById("event-battery-id").value = correction.dataset.batteryId;
      document.getElementById("event-type").value = "CORRECTED";
      document.getElementById("corrects-event-id").value = correction.dataset.correctEvent;
      updateEventFields();
      showView("event");
    }
  });

  document.getElementById("actor-select").addEventListener("change", event => {
    state.actorId = event.target.value;
    localStorage.setItem("battery-passport-actor", state.actorId);
    renderSigner();
    toast("Signing account changed", `${actor().organization_name} will be used for the next server-side role check.`);
  });
  document.getElementById("refresh-button").addEventListener("click", () => refresh(true).catch(() => {}));
  document.getElementById("registry-search").addEventListener("input", renderRegistry);
  document.getElementById("state-filter").addEventListener("change", renderRegistry);
  document.getElementById("register-form").addEventListener("submit", handleRegister);
  document.getElementById("event-form").addEventListener("submit", handleEvent);
  document.getElementById("verify-form").addEventListener("submit", handleVerify);
  document.getElementById("event-type").addEventListener("change", updateEventFields);
  document.getElementById("timeline-scroll").addEventListener("scroll", updateTimelineProgress, { passive: true });

  document.getElementById("passport-search-form").addEventListener("submit", event => {
    event.preventDefault();
    loadPassport(document.getElementById("passport-search").value).catch(() => {});
  });
  document.getElementById("passport-add-event").addEventListener("click", () => {
    document.getElementById("event-battery-id").value = state.selectedBatteryId;
    showView("event");
  });
  document.getElementById("passport-verify-event").addEventListener("click", () => {
    document.getElementById("verify-battery-id").value = state.selectedBatteryId;
    showView("verify");
    loadVerifyEvents(state.selectedBatteryId);
  });
  document.getElementById("passport-validate").addEventListener("click", runValidation);
  document.getElementById("validate-chain-button").addEventListener("click", runValidation);
  document.getElementById("context-validate").addEventListener("click", runValidation);

  document.getElementById("verify-battery-id").addEventListener("change", event => {
    state.selectedBatteryId = event.target.value;
    document.getElementById("verification-result").innerHTML = "<div class='result-placeholder'><svg><use href='#i-shield'></use></svg><h2>No comparison yet</h2><p>The expected and calculated hashes will appear here.</p></div>";
    loadVerifyEvents(event.target.value);
  });
  document.getElementById("verify-event-id").addEventListener("change", updateCommittedHash);

  document.querySelectorAll(".file-field input[type=file]").forEach(input => input.addEventListener("change", () => {
    const label = input.closest(".file-field");
    const file = input.files[0];
    if (!file) return;
    label.classList.add("has-file");
    label.querySelector("strong").textContent = file.name;
    label.querySelector("small").textContent = `${(file.size / 1024).toFixed(1)} KB · ready for hashing`;
  }));

  const registerId = document.getElementById("register-battery-id");
  const registerReference = document.getElementById("register-reference");
  registerReference.addEventListener("input", () => { registerReference.dataset.manual = "true"; });
  registerId.addEventListener("input", () => {
    registerId.value = registerId.value.toUpperCase();
    if (!registerReference.dataset.manual) {
      const id = registerId.value || "BATTERY-ID";
      registerReference.value = `repository://production/${id}/certificate.pdf`;
    }
  });
}

async function initialize() {
  attachListeners();
  updateEventFields();
  try {
    await refresh();
    const requestedBattery = new URLSearchParams(location.search).get("battery");
    const requestedView = location.hash.slice(1);
    if (requestedBattery) await loadPassport(requestedBattery, false);
    if (requestedBattery || requestedView === "passport") {
      if (state.passport) showView("passport");
      else showView("passport");
    } else {
      showView(views.includes(requestedView) ? requestedView : "overview");
    }
  } catch (error) {
    console.error("Application initialization failed", error);
  }
}

initialize();
