const state = {
  token: "",
  user: null,
  exams: [],
};

const loginCard = document.getElementById("loginCard");
const appCard = document.getElementById("appCard");
const loginForm = document.getElementById("loginForm");
const whoami = document.getElementById("whoami");
const message = document.getElementById("message");
const examsDiv = document.getElementById("exams");
const regsDiv = document.getElementById("registrations");
const auditDiv = document.getElementById("audit");
const logoutBtn = document.getElementById("logoutBtn");
const loadExamsBtn = document.getElementById("loadExamsBtn");
const loadMyRegsBtn = document.getElementById("loadMyRegsBtn");
const loadAuditBtn = document.getElementById("loadAuditBtn");
const capacityForm = document.getElementById("capacityForm");
const officerTitle = document.getElementById("officerTitle");
const auditTitle = document.getElementById("auditTitle");

function setMessage(text, ok = true) {
  message.textContent = text;
  message.style.color = ok ? "#0f766e" : "#b91c1c";
}

async function api(path, options = {}) {
  const headers = options.headers || {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  if (!headers["Content-Type"] && options.body) headers["Content-Type"] = "application/json";

  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function renderExams() {
  examsDiv.innerHTML = "";
  const wrap = document.createElement("div");
  wrap.className = "grid";

  state.exams.forEach((e) => {
    const item = document.createElement("div");
    item.className = "item";
    item.innerHTML = `
      <h4>${e.code} - ${e.title}</h4>
      <p>Date: ${e.exam_date}</p>
      <p>Capacity: ${e.capacity}</p>
      <p>Seats Available: ${e.seats_available}</p>
    `;

    if (state.user.role === "student") {
      const actions = document.createElement("div");
      actions.className = "inline-actions";
      const btn = document.createElement("button");
      btn.textContent = "Register";
      btn.addEventListener("click", async () => {
        try {
          await api("/api/registrations", {
            method: "POST",
            body: JSON.stringify({ examId: e.id }),
          });
          setMessage(`Registered for ${e.code}`);
          await loadExams();
          await loadRegistrations();
        } catch (err) {
          setMessage(err.message, false);
        }
      });
      actions.appendChild(btn);
      item.appendChild(actions);
    }

    wrap.appendChild(item);
  });

  examsDiv.appendChild(wrap);
}

async function loadExams() {
  try {
    state.exams = await api("/api/exams");
    renderExams();
  } catch (err) {
    setMessage(err.message, false);
  }
}

async function loadRegistrations() {
  if (state.user.role !== "student") {
    regsDiv.innerHTML = "<p>Only students have personal registrations.</p>";
    return;
  }
  try {
    const rows = await api("/api/registrations/my");
    regsDiv.innerHTML = "";
    const wrap = document.createElement("div");
    wrap.className = "grid";
    rows.forEach((r) => {
      const item = document.createElement("div");
      item.className = "item";
      item.innerHTML = `
        <h4>${r.code} - ${r.title}</h4>
        <p>Status: ${r.status}</p>
        <p>Exam Date: ${r.exam_date}</p>
      `;
      if (r.status === "CONFIRMED") {
        const cancelBtn = document.createElement("button");
        cancelBtn.textContent = "Cancel Registration";
        cancelBtn.addEventListener("click", async () => {
          try {
            await api(`/api/registrations/${r.id}`, { method: "DELETE" });
            setMessage(`Cancelled ${r.code}`);
            await loadExams();
            await loadRegistrations();
          } catch (err) {
            setMessage(err.message, false);
          }
        });
        item.appendChild(cancelBtn);
      }
      wrap.appendChild(item);
    });
    regsDiv.appendChild(wrap);
  } catch (err) {
    setMessage(err.message, false);
  }
}

async function loadAudit() {
  if (!["officer", "admin"].includes(state.user.role)) return;
  try {
    const rows = await api("/api/audit?limit=25");
    auditDiv.innerHTML = "";
    const wrap = document.createElement("div");
    wrap.className = "grid";
    rows.forEach((r) => {
      const item = document.createElement("div");
      item.className = "item";
      item.innerHTML = `
        <p><strong>${r.action}</strong> by ${r.actor_username}</p>
        <p>Target: ${r.target_type} ${r.target_id}</p>
        <p>Result: ${r.result}</p>
        <p>Time: ${r.timestamp}</p>
      `;
      wrap.appendChild(item);
    });
    auditDiv.appendChild(wrap);
  } catch (err) {
    setMessage(err.message, false);
  }
}

function enterApp() {
  loginCard.classList.add("hidden");
  appCard.classList.remove("hidden");
  whoami.textContent = `Signed in as ${state.user.username} (${state.user.role})`;

  const officerMode = ["officer", "admin"].includes(state.user.role);
  capacityForm.classList.toggle("hidden", !officerMode);
  officerTitle.classList.toggle("hidden", !officerMode);
  loadAuditBtn.classList.toggle("hidden", !officerMode);
  auditTitle.classList.toggle("hidden", !officerMode);

  if (!officerMode) {
    auditDiv.innerHTML = "";
  }
}

loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const username = document.getElementById("username").value.trim();
  const password = document.getElementById("password").value.trim();
  try {
    const result = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    state.token = result.token;
    state.user = result.user;
    setMessage("Login successful");
    enterApp();
    await loadExams();
    await loadRegistrations();
    if (["officer", "admin"].includes(state.user.role)) await loadAudit();
  } catch (err) {
    setMessage(err.message, false);
  }
});

logoutBtn.addEventListener("click", () => {
  state.token = "";
  state.user = null;
  state.exams = [];
  loginCard.classList.remove("hidden");
  appCard.classList.add("hidden");
  examsDiv.innerHTML = "";
  regsDiv.innerHTML = "";
  auditDiv.innerHTML = "";
  setMessage("Logged out");
});

loadExamsBtn.addEventListener("click", loadExams);
loadMyRegsBtn.addEventListener("click", loadRegistrations);
loadAuditBtn.addEventListener("click", loadAudit);

capacityForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const examId = Number(document.getElementById("capExamId").value);
  const capacity = Number(document.getElementById("capacity").value);
  try {
    await api(`/api/exams/${examId}/capacity`, {
      method: "PATCH",
      body: JSON.stringify({ capacity }),
    });
    setMessage("Capacity updated");
    await loadExams();
    await loadAudit();
  } catch (err) {
    setMessage(err.message, false);
  }
});
