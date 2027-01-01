(() => {
  "use strict";

  const STORAGE_KEY = "medcontrol_ai_state_v1";

  const state = {
    report: null,
    selectedFile: null,
    profile: {
      name: "",
      age: "",
      gender: "",
      blood: "",
      allergies: "",
      notes: "",
    },
    schedule: [],
    chat: [
      {
        role: "bot",
        text: "### Welcome to Your Personal Doctor Assistant\nUpload a medical report PDF in the **Command Center** (or load a sample report), and I will summarize your findings, explain conditions & best treatments, suggest safe home remedies, and monitor your medications.",
      },
    ],
    geminiKey: "",
  };

  // ---------- Helpers ----------
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderSimpleMarkdown(md) {
    const lines = String(md || "").split("\n");
    let html = "";
    let inList = false;

    const closeList = () => {
      if (inList) {
        html += "</ul>";
        inList = false;
      }
    };

    const formatInline = (text) =>
      esc(text)
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/\*(.+?)\*/g, "<em>$1</em>")
        .replace(/`(.+?)`/g, "<code>$1</code>");

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) {
        closeList();
        continue;
      }
      if (line === "---") {
        closeList();
        html += "<hr />";
        continue;
      }
      if (line.startsWith("### ")) {
        closeList();
        html += `<h3>${formatInline(line.slice(4))}</h3>`;
        continue;
      }
      if (line.startsWith("- ") || line.startsWith("* ")) {
        if (!inList) {
          html += "<ul>";
          inList = true;
        }
        html += `<li>${formatInline(line.slice(2))}</li>`;
        continue;
      }
      closeList();
      html += `<p>${formatInline(line)}</p>`;
    }
    closeList();
    return html;
  }

  function getAllergiesList() {
    return (state.profile.allergies || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }

  function apiHeaders(extra = {}) {
    const headers = { ...extra };
    if (state.geminiKey) {
      headers["X-Gemini-Api-Key"] = state.geminiKey;
    }
    return headers;
  }

  function saveState() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Ignore quota errors
    }
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed.profile) state.profile = { ...state.profile, ...parsed.profile };
      if (Array.isArray(parsed.schedule)) state.schedule = parsed.schedule;
      if (Array.isArray(parsed.chat) && parsed.chat.length) state.chat = parsed.chat;
      if (parsed.report) state.report = parsed.report;
      if (typeof parsed.geminiKey === "string") state.geminiKey = parsed.geminiKey;
    } catch {
      // Ignore corrupt storage
    }
  }

  // ---------- Tab Navigation ----------
  const TAB_TITLES = {
    overview: "Patient Health Command Center",
    summary: "PDF Medical Report Summary",
    diseases: "Disease Explanations & Best Treatments",
    remedies: "Home Remedies, Diet & Lifestyle Care",
    medications: "Medication Expert & Daily Schedule",
    assistant: "Personal Doctor Assistant",
  };

  function switchTab(tabId) {
    $$(".nav-item").forEach((btn) => btn.classList.toggle("active", btn.dataset.tab === tabId));
    $$(".tab-panel").forEach((panel) => panel.classList.toggle("active", panel.id === `tab-${tabId}`));
    $("#page-title").textContent = TAB_TITLES[tabId] || "MedControl AI";
  }

  // ---------- Renderers ----------
  function renderProfileForm() {
    $("#prof-name").value = state.profile.name || "";
    $("#prof-age").value = state.profile.age || "";
    $("#prof-gender").value = state.profile.gender || "";
    $("#prof-blood").value = state.profile.blood || "";
    $("#prof-allergies").value = state.profile.allergies || "";
    $("#prof-notes").value = state.profile.notes || "";
    $("#gemini-key-input").value = state.geminiKey || "";
  }

  function renderKPIs() {
    const r = state.report;
    const condCount = r ? r.conditions.length : 0;
    const labs = r ? r.labs : [];
    const abCount = labs.filter((l) => l.status !== "normal").length;
    const medCount = state.schedule.length;
    const takenCount = state.schedule.filter((m) => m.taken).length;
    const pct = medCount > 0 ? Math.round((takenCount / medCount) * 100) : 0;

    const ixData = r ? r.interactions : null;
    const alertCount = ixData ? ixData.interactions.length + ixData.allergy_alerts.length : 0;

    $("#kpi-conditions").textContent = condCount;
    $("#kpi-abnormal").textContent = abCount;
    $("#kpi-labs-total").textContent = `${labs.length} total markers parsed`;
    $("#kpi-meds").textContent = medCount;
    $("#kpi-adherence-sub").textContent = `${takenCount} of ${medCount} taken today`;
    $("#kpi-alerts").textContent = alertCount;
    $("#kpi-alerts").className = `kpi-value ${alertCount > 0 ? "text-red" : "text-teal"}`;

    $("#badge-labs").textContent = labs.length;
    $("#badge-conditions").textContent = condCount;
    $("#badge-meds").textContent = medCount;
    $("#sidebar-adherence").textContent = `${pct}%`;
    $("#sidebar-adherence-bar").style.width = `${pct}%`;

    $("#active-report-label").textContent = r
      ? `Active PDF: ${r.filename} (${r.page_count} page${r.page_count !== 1 ? "s" : ""}) • ${r.summary.headline}`
      : "No PDF report loaded yet — upload a medical report or test a sample below.";
  }

  function renderSummaryTab() {
    const r = state.report;
    if (!r) {
      $("#summary-empty").classList.remove("hidden");
      $("#summary-content").classList.add("hidden");
      return;
    }
    $("#summary-empty").classList.add("hidden");
    $("#summary-content").classList.remove("hidden");

    $("#sum-headline").textContent = r.summary.headline;
    $("#sum-overview").textContent = r.summary.overview;
    $("#sum-highlights").innerHTML = r.summary.highlights.map((h) => `<li>${esc(h)}</li>`).join("");

    const pInfo = r.summary.patient_info || {};
    const chips = Object.entries(pInfo).map(
      ([k, v]) => `<span class="meta-chip"><strong>${esc(k.toUpperCase())}:</strong> ${esc(v)}</span>`
    );
    $("#sum-patient-meta").innerHTML = chips.join("");

    if (r.ai_synthesis) {
      $("#ai-synthesis-card").classList.remove("hidden");
      $("#ai-synthesis-body").innerHTML = renderSimpleMarkdown(r.ai_synthesis);
    } else {
      $("#ai-synthesis-card").classList.add("hidden");
    }

    if (r.labs.length) {
      $("#labs-table-body").innerHTML = r.labs
        .map(
          (l) => `
          <tr>
            <td><strong>${esc(l.name)}</strong></td>
            <td><code>${esc(l.value)} ${esc(l.unit)}</code></td>
            <td>${esc(l.reference_range)}</td>
            <td><span class="status-badge badge-${esc(l.status)}">${esc(l.status)}</span></td>
            <td>${esc(l.interpretation)}</td>
          </tr>`
        )
        .join("");
    } else {
      $("#labs-table-body").innerHTML = `<tr><td colspan="5" class="muted-text">No structured numeric lab values matched in this PDF. Check the raw text below.</td></tr>`;
    }

    $("#raw-pdf-text").textContent = r.raw_text || "";
  }

  function renderDiseasesAndRemedies() {
    const conditions = state.report?.conditions || [];
    if (!conditions.length) {
      $("#diseases-empty").classList.remove("hidden");
      $("#diseases-list").innerHTML = "";
      $("#remedies-empty").classList.remove("hidden");
      $("#remedies-list").innerHTML = "";
      return;
    }

    $("#diseases-empty").classList.add("hidden");
    $("#remedies-empty").classList.add("hidden");

    $("#diseases-list").innerHTML = conditions
      .map(
        (c) => `
        <article class="card">
          <div class="card-header">
            <div>
              <span class="pill-tag">Condition Explained</span>
              <h2 class="mt-sm">${esc(c.name)}</h2>
            </div>
          </div>
          <p class="lead-text">${esc(c.overview)}</p>
          <p class="muted-text"><strong>Why it matters:</strong> ${esc(c.why_it_matters)}</p>
          <div class="split-panels">
            <div class="sub-box">
              <h3>Best Evidence-Based Medical Treatments</h3>
              <ul>${c.best_treatments.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
            </div>
            <div class="sub-box">
              <h3>Supportive Home Care Preview</h3>
              <ul>${c.home_remedies.slice(0, 3).map((h) => `<li>${esc(h)}</li>`).join("")}</ul>
            </div>
          </div>
          <div class="red-flag-box">
            <strong>Urgent Warning Signs (Seek Immediate Care):</strong>
            <ul>${c.red_flags.map((rf) => `<li>${esc(rf)}</li>`).join("")}</ul>
          </div>
        </article>`
      )
      .join("");

    $("#remedies-list").innerHTML = conditions
      .map(
        (c) => `
        <article class="card">
          <div class="card-header">
            <div>
              <span class="pill-tag">Home Care &amp; Nutrition</span>
              <h2 class="mt-sm">${esc(c.name)}</h2>
            </div>
          </div>
          <div class="split-panels">
            <div class="sub-box">
              <h3>Recommended Home Remedies &amp; Habits</h3>
              <ul>${c.home_remedies.map((h) => `<li>${esc(h)}</li>`).join("")}</ul>
            </div>
            <div class="sub-box">
              <h3>Things to Avoid / Caution</h3>
              <ul>${c.things_to_avoid.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>
            </div>
          </div>
        </article>`
      )
      .join("");
  }

  function renderMedicationSchedule() {
    const list = $("#med-schedule-list");
    if (!state.schedule.length) {
      list.innerHTML = `<div class="muted-text">No medications scheduled yet. Upload a PDF prescription or add one above.</div>`;
    } else {
      list.innerHTML = state.schedule
        .map(
          (item, idx) => `
          <div class="schedule-item ${item.taken ? "taken" : ""}">
            <div class="schedule-left">
              <input type="checkbox" data-toggle-med="${idx}" ${item.taken ? "checked" : ""} aria-label="Mark ${esc(item.name)} as taken" />
              <div>
                <div><strong>${esc(item.name)}</strong> <span class="muted-text">${esc(item.dosage || "")}</span></div>
                <span class="slot-pill">${esc(item.slot || "Daily")}</span>
              </div>
            </div>
            <button class="btn btn-danger-ghost btn-sm" data-remove-med="${idx}">Remove</button>
          </div>`
        )
        .join("");
    }

    const expertGrid = $("#med-expert-cards");
    const detailedMeds = state.report?.medications || [];
    if (!detailedMeds.length) {
      expertGrid.innerHTML = `<div class="muted-text">Upload a prescription/report PDF to view deep-dive pharmacology, food timing, and side-effect guidance for each medicine.</div>`;
    } else {
      expertGrid.innerHTML = detailedMeds
        .map(
          (m) => `
          <div class="med-card">
            <h3>${esc(m.name)}</h3>
            <div class="med-class">${esc(m.class)} • <code>${esc(m.detected_dosage)}</code></div>
            <div class="med-detail"><strong>Purpose:</strong> ${esc(m.purpose)}</div>
            <div class="med-detail"><strong>How to Take:</strong> ${esc(m.how_to_take)}</div>
            <div class="med-detail"><strong>Food / Timing Cautions:</strong> ${esc((m.food_avoid || []).join("; "))}</div>
            <div class="med-detail"><strong>Common Side Effects:</strong> ${esc((m.common_side_effects || []).join(", "))}</div>
            <div class="med-detail text-red"><strong>Watch Out:</strong> ${esc((m.serious_warnings || []).join(" "))}</div>
            <div class="med-detail"><strong>Missed Dose:</strong> ${esc(m.missed_dose)}</div>
          </div>`
        )
        .join("");
    }
  }

  function renderInteractions(ix) {
    const panel = $("#interactions-panel");
    if (!state.schedule.length && !ix) {
      panel.innerHTML = `<div class="muted-text">Add or load medications to run automated interaction and allergy safety checks.</div>`;
      return;
    }

    const data = ix || state.report?.interactions;
    if (!data) {
      panel.innerHTML = `<div class="muted-text">Click "Re-Check Safety" to scan your current medication list.</div>`;
      return;
    }

    const blocks = [];
    for (const a of data.allergy_alerts || []) {
      blocks.push(`<div class="alert-box alert-high"><strong>⚠️ ${esc(a.title)}</strong><div>${esc(a.detail)}</div><div><em>Action:</em> ${esc(a.recommendation)}</div></div>`);
    }
    for (const i of data.interactions || []) {
      blocks.push(`<div class="alert-box alert-${esc(i.severity)}"><strong>${esc(i.title)}</strong><div>${esc(i.detail)}</div><div><em>Action:</em> ${esc(i.recommendation)}</div></div>`);
    }
    for (const p of data.condition_precautions || []) {
      blocks.push(`<div class="alert-box alert-moderate"><strong>Condition Precaution:</strong> ${esc(p)}</div>`);
    }

    if (!blocks.length) {
      blocks.push(`<div class="alert-box alert-safe"><strong>✅ No Major Interactions Detected</strong><div>Checked ${data.checked_count} medication(s) against known drug rules and your listed allergies.</div></div>`);
    }

    panel.innerHTML = blocks.join("");
  }

  function renderChat() {
    const box = $("#chat-messages");
    box.innerHTML = state.chat
      .map((m) =>
        m.role === "user"
          ? `<div class="msg msg-user">${esc(m.text)}</div>`
          : `<div class="msg msg-bot">${renderSimpleMarkdown(m.text)}</div>`
      )
      .join("");
    box.scrollTop = box.scrollHeight;
  }

  function renderAll() {
    renderProfileForm();
    renderKPIs();
    renderSummaryTab();
    renderDiseasesAndRemedies();
    renderMedicationSchedule();
    renderInteractions(state.report?.interactions);
    renderChat();
  }

  // ---------- API Interactions ----------
  function syncScheduleFromReport(report) {
    const meds = report.medications || [];
    const guessSlot = (sig) => {
      const s = (sig || "").toLowerCase();
      if (s.includes("bedtime") || s.includes("night") || s.includes("dinner")) return "Bedtime";
      if (s.includes("lunch") || s.includes("afternoon")) return "Afternoon";
      if (s.includes("evening")) return "Evening";
      return "Morning";
    };

    state.schedule = meds.map((m) => ({
      name: m.name,
      dosage: m.detected_dosage,
      slot: guessSlot(m.detected_dosage),
      taken: false,
    }));

    // Auto-populate patient profile if empty
    const pi = report.summary?.patient_info || {};
    if (!state.profile.name && pi.name) state.profile.name = pi.name;
    if (!state.profile.age && pi.age) state.profile.age = pi.age.replace(/\D/g, "");
    if (!state.profile.gender && pi.gender) state.profile.gender = pi.gender;
  }

  async function applyAnalyzedReport(report) {
    state.report = report;
    syncScheduleFromReport(report);
    state.chat.push({
      role: "bot",
      text: `### Report Loaded: ${report.filename}\n${report.summary.overview}\n\nAsk me anything about your lab markers, conditions, medications, or home care!`,
    });
    saveState();
    renderAll();
    switchTab("summary");
  }

  async function loadSampleCatalog() {
    try {
      const resp = await fetch("/api/sample-reports");
      const items = await resp.json();
      $("#sample-reports-list").innerHTML = items
        .map(
          (item) => `
          <div class="sample-item">
            <div>
              <div class="sample-title">${esc(item.title)}</div>
              <div class="sample-desc">${esc(item.description)}</div>
            </div>
            <div class="sample-actions">
              <a class="btn btn-ghost btn-sm" href="/api/sample-reports/${esc(item.id)}/download" download>PDF</a>
              <button class="btn btn-secondary btn-sm" data-analyze-sample="${esc(item.id)}">Analyze</button>
            </div>
          </div>`
        )
        .join("");
    } catch {
      $("#sample-reports-list").innerHTML = `<div class="muted-text">Unable to reach backend sample catalog.</div>`;
    }
  }

  async function runSampleAnalysis(sampleId) {
    $("#upload-status").textContent = "Analyzing sample clinical PDF...";
    const fd = new FormData();
    fd.append("allergies", JSON.stringify(getAllergiesList()));
    try {
      const resp = await fetch(`/api/sample-reports/${encodeURIComponent(sampleId)}/analyze`, {
        method: "POST",
        headers: apiHeaders(),
        body: fd,
      });
      if (!resp.ok) throw new Error(await resp.text());
      const data = await resp.json();
      $("#upload-status").textContent = "";
      await applyAnalyzedReport(data);
    } catch (err) {
      $("#upload-status").textContent = `Error: ${err.message}`;
    }
  }

  async function analyzeSelectedFile() {
    if (!state.selectedFile) return;
    $("#analyze-btn").disabled = true;
    $("#upload-status").textContent = "Extracting & analyzing PDF...";

    const fd = new FormData();
    fd.append("file", state.selectedFile);
    fd.append("allergies", JSON.stringify(getAllergiesList()));

    try {
      const resp = await fetch("/api/analyze-pdf", {
        method: "POST",
        headers: apiHeaders(),
        body: fd,
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "Failed to analyze PDF");
      $("#upload-status").textContent = "";
      await applyAnalyzedReport(data);
    } catch (err) {
      $("#upload-status").textContent = `Error: ${err.message}`;
    } finally {
      $("#analyze-btn").disabled = false;
    }
  }

  async function recheckInteractions() {
    const meds = state.schedule.map((m) => m.name);
    const conditions = (state.report?.conditions || []).map((c) => c.name);
    try {
      const resp = await fetch("/api/check-interactions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          medications: meds,
          allergies: getAllergiesList(),
          conditions,
        }),
      });
      const ix = await resp.json();
      if (state.report) state.report.interactions = ix;
      saveState();
      renderKPIs();
      renderInteractions(ix);
    } catch {
      // Ignore transient failure
    }
  }

  async function sendDoctorQuestion(question) {
    const trimmed = question.trim();
    if (!trimmed) return;
    state.chat.push({ role: "user", text: trimmed });
    renderChat();
    $("#chat-input").value = "";
    $("#chat-send-btn").disabled = true;

    try {
      const resp = await fetch("/api/chat", {
        method: "POST",
        headers: apiHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          question: trimmed,
          report_context: state.report,
          patient_profile: {
            ...state.profile,
            allergies: getAllergiesList(),
            medications: state.schedule,
          },
        }),
      });
      const data = await resp.json();
      state.chat.push({ role: "bot", text: data.reply || "Unable to generate reply." });
    } catch (err) {
      state.chat.push({ role: "bot", text: `Error contacting assistant: ${err.message}` });
    } finally {
      $("#chat-send-btn").disabled = false;
      saveState();
      renderChat();
    }
  }

  // ---------- Event Wiring ----------
  function bindEvents() {
    $$(".nav-item").forEach((btn) =>
      btn.addEventListener("click", () => switchTab(btn.dataset.tab))
    );

    document.body.addEventListener("click", (e) => {
      const jumpBtn = e.target.closest("[data-jump]");
      if (jumpBtn) switchTab(jumpBtn.dataset.jump);

      const sampleBtn = e.target.closest("[data-analyze-sample]");
      if (sampleBtn) runSampleAnalysis(sampleBtn.dataset.analyzeSample);

      const removeBtn = e.target.closest("[data-remove-med]");
      if (removeBtn) {
        const idx = Number(removeBtn.dataset.removeMed);
        state.schedule.splice(idx, 1);
        saveState();
        renderMedicationSchedule();
        recheckInteractions();
      }

      const chip = e.target.closest("[data-prompt]");
      if (chip) sendDoctorQuestion(chip.dataset.prompt);
    });

    document.body.addEventListener("change", (e) => {
      const toggle = e.target.closest("[data-toggle-med]");
      if (toggle) {
        const idx = Number(toggle.dataset.toggleMed);
        if (state.schedule[idx]) {
          state.schedule[idx].taken = toggle.checked;
          saveState();
          renderKPIs();
          renderMedicationSchedule();
        }
      }
    });

    // Drop zone
    const dropZone = $("#drop-zone");
    const fileInput = $("#pdf-input");

    const setFile = (file) => {
      if (!file) return;
      state.selectedFile = file;
      $("#selected-file-name").textContent = `${file.name} (${Math.round(file.size / 1024)} KB)`;
      $("#selected-file-name").classList.remove("hidden");
      $("#analyze-btn").disabled = false;
    };

    dropZone.addEventListener("click", () => fileInput.click());
    dropZone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });
    fileInput.addEventListener("change", (e) => setFile(e.target.files[0]));
    dropZone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropZone.classList.add("dragover");
    });
    dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
    dropZone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropZone.classList.remove("dragover");
      setFile(e.dataTransfer.files[0]);
    });

    $("#analyze-btn").addEventListener("click", analyzeSelectedFile);

    // Profile form
    $("#profile-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.profile = {
        name: $("#prof-name").value.trim(),
        age: $("#prof-age").value.trim(),
        gender: $("#prof-gender").value,
        blood: $("#prof-blood").value,
        allergies: $("#prof-allergies").value.trim(),
        notes: $("#prof-notes").value.trim(),
      };
      saveState();
      recheckInteractions();
      $("#profile-saved-msg").textContent = "Profile saved & safety checks updated.";
      setTimeout(() => {
        $("#profile-saved-msg").textContent = "";
      }, 3000);
    });

    // Add med form
    $("#add-med-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const name = $("#new-med-name").value.trim();
      const dosage = $("#new-med-dose").value.trim();
      const slot = $("#new-med-slot").value;
      if (!name) return;
      state.schedule.push({ name, dosage, slot, taken: false });
      $("#new-med-name").value = "";
      $("#new-med-dose").value = "";
      saveState();
      renderMedicationSchedule();
      recheckInteractions();
    });

    $("#reset-today-btn").addEventListener("click", () => {
      state.schedule.forEach((m) => {
        m.taken = false;
      });
      saveState();
      renderKPIs();
      renderMedicationSchedule();
    });

    $("#recheck-ix-btn").addEventListener("click", recheckInteractions);

    // Chat
    $("#chat-form").addEventListener("submit", (e) => {
      e.preventDefault();
      sendDoctorQuestion($("#chat-input").value);
    });
    $("#clear-chat-btn").addEventListener("click", () => {
      state.chat = [state.chat[0]];
      saveState();
      renderChat();
    });

    // Settings modal
    const toggleModal = (open) => $("#settings-modal").classList.toggle("hidden", !open);
    $("#open-settings-btn").addEventListener("click", () => toggleModal(true));
    $("#close-settings-btn").addEventListener("click", () => toggleModal(false));
    $("#settings-backdrop").addEventListener("click", () => toggleModal(false));
    $("#settings-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.geminiKey = $("#gemini-key-input").value.trim();
      saveState();
      toggleModal(false);
    });
    $("#wipe-data-btn").addEventListener("click", () => {
      localStorage.removeItem(STORAGE_KEY);
      window.location.reload();
    });
  }

  // ---------- Init ----------
  loadState();
  bindEvents();
  renderAll();
  loadSampleCatalog();
})();
