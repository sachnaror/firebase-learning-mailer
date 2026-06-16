const state = {
  pin: sessionStorage.getItem("learningMailerPin") || "",
  jobs: [],
};

const pinPanel = document.querySelector("#pinPanel");
const appPanel = document.querySelector("#appPanel");
const pinForm = document.querySelector("#pinForm");
const pinInput = document.querySelector("#pinInput");
const pinError = document.querySelector("#pinError");
const statusEl = document.querySelector("#status");
const jobsGrid = document.querySelector("#jobsGrid");
const saveBtn = document.querySelector("#saveBtn");
const refreshBtn = document.querySelector("#refreshBtn");

pinInput.value = state.pin;

pinForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  state.pin = pinInput.value.trim();
  sessionStorage.setItem("learningMailerPin", state.pin);
  await loadConfig();
});

saveBtn.addEventListener("click", saveConfig);
refreshBtn.addEventListener("click", loadConfig);

if (state.pin) {
  loadConfig();
}

async function api(path, options = {}) {
  const response = await fetch(`/api/${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });
  const payload = await response.json();
  if (!response.ok || !payload.ok) {
    throw new Error(payload.error || "Request failed");
  }
  return payload;
}

async function loadConfig() {
  setBusy(true, "Loading dashboard...");
  pinError.textContent = "";
  try {
    const payload = await api(`config?pin=${encodeURIComponent(state.pin)}`);
    state.jobs = payload.jobs || [];
    pinPanel.classList.add("hidden");
    appPanel.classList.remove("hidden");
    renderJobs();
    setStatus("Loaded");
  } catch (error) {
    appPanel.classList.add("hidden");
    pinPanel.classList.remove("hidden");
    pinError.textContent = error.message;
    setStatus("Ready");
  } finally {
    setBusy(false);
  }
}

async function saveConfig() {
  collectJobs();
  setBusy(true, "Saving changes...");
  try {
    const payload = await api("config", {
      method: "POST",
      body: JSON.stringify({ pin: state.pin, jobs: state.jobs }),
    });
    state.jobs = payload.jobs || state.jobs;
    renderJobs();
    setStatus("Saved");
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
}

async function sendNow(jobId) {
  collectJobs();
  await saveConfig();
  setBusy(true, "Generating and sending email...");
  try {
    await api("send-now", {
      method: "POST",
      body: JSON.stringify({ pin: state.pin, jobId }),
    });
    await loadConfig();
    setStatus("Email sent");
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setBusy(false);
  }
}

function renderJobs() {
  jobsGrid.innerHTML = "";
  for (const job of state.jobs) {
    const card = document.createElement("article");
    card.className = "job-card";
    card.dataset.jobId = job.id;
    card.innerHTML = `
      <div class="job-head">
        <div>
          <p class="eyebrow">${escapeHtml(job.id.replaceAll("_", " "))}</p>
          <h2>${escapeHtml(job.title || "")}</h2>
        </div>
        <label class="switch">
          <input data-field="enabled" type="checkbox" ${job.enabled ? "checked" : ""} />
          On
        </label>
      </div>
      <div class="job-body">
        <label>Title<input data-field="title" value="${escapeAttr(job.title || "")}" /></label>
        <label>Receiver email<input data-field="receiverEmail" type="email" value="${escapeAttr(job.receiverEmail || "")}" /></label>
        <label>Sender Gmail<input data-field="senderEmail" type="email" value="${escapeAttr(job.senderEmail || "")}" /></label>
        <div class="row">
          <label>Schedule
            <select data-field="scheduleMode">
              <option value="daily_at" ${job.scheduleMode !== "interval" ? "selected" : ""}>Daily time</option>
              <option value="interval" ${job.scheduleMode === "interval" ? "selected" : ""}>Interval</option>
            </select>
          </label>
          <label>Daily time<input data-field="dailyTime" type="time" value="${escapeAttr(job.dailyTime || "03:00")}" /></label>
        </div>
        <div class="row">
          <label>Interval hours<input data-field="intervalHours" type="number" min="1" max="168" value="${escapeAttr(job.intervalHours || 24)}" /></label>
          <label>Model<input data-field="model" value="${escapeAttr(job.model || "gpt-5.4")}" /></label>
        </div>
        <label>Email subject<input data-field="subject" value="${escapeAttr(job.subject || "")}" /></label>
        <label>Topic<textarea data-field="topic">${escapeHtml(job.topic || "")}</textarea></label>
        <label>AI prompt<textarea data-field="prompt">${escapeHtml(job.prompt || "")}</textarea></label>
        <div class="meta">
          Last status: ${escapeHtml(job.lastStatus || "not sent yet")}<br />
          Last sent: ${escapeHtml(formatDate(job.lastSentAt))}
          ${job.lastError ? `<br />Error: ${escapeHtml(job.lastError)}` : ""}
        </div>
        <div class="card-actions">
          <button type="button" data-send="${escapeAttr(job.id)}">Send now</button>
        </div>
      </div>
    `;
    card.querySelector("[data-send]").addEventListener("click", () => sendNow(job.id));
    jobsGrid.appendChild(card);
  }
}

function collectJobs() {
  const cards = [...document.querySelectorAll(".job-card")];
  state.jobs = cards.map((card) => {
    const original = state.jobs.find((job) => job.id === card.dataset.jobId) || {};
    const next = { ...original };
    card.querySelectorAll("[data-field]").forEach((field) => {
      const key = field.dataset.field;
      if (field.type === "checkbox") next[key] = field.checked;
      else if (field.type === "number") next[key] = Number(field.value);
      else next[key] = field.value;
    });
    return next;
  });
}

function setBusy(isBusy, message) {
  saveBtn.disabled = isBusy;
  refreshBtn.disabled = isBusy;
  document.querySelectorAll("[data-send]").forEach((button) => {
    button.disabled = isBusy;
  });
  if (message) setStatus(message);
}

function setStatus(message, isError = false) {
  statusEl.textContent = message;
  statusEl.style.color = isError ? "var(--danger)" : "var(--muted)";
}

function formatDate(value) {
  if (!value) return "never";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString();
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttr(value) {
  return escapeHtml(value);
}
