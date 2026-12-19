/**
 * Campus Complaint & Maintenance Management System
 * Frontend JavaScript connected to local Python + SQLite REST APIs
 */

(function () {
  "use strict";

  const SESSION_KEY = "ccms_portal_session_v2";

  // ==================== SESSION & API CLIENT ====================
  function getSession() {
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw);
    } catch (e) {
      return null;
    }
  }

  function setSession(token, user) {
    if (!token || !user) {
      sessionStorage.removeItem(SESSION_KEY);
      return;
    }
    sessionStorage.setItem(SESSION_KEY, JSON.stringify({ token, user }));
  }

  async function apiFetch(path, options = {}) {
    const session = getSession();
    const headers = Object.assign(
      { "Content-Type": "application/json" },
      options.headers || {}
    );
    if (session && session.token) {
      headers["X-Session-Token"] = session.token;
    }

    const res = await fetch(path, Object.assign({}, options, { headers }));
    if (res.status === 401 && path !== "/api/login") {
      setSession(null, null);
      closeModal();
      renderApp();
      throw new Error("Session expired. Please sign in again.");
    }

    const contentType = res.headers.get("Content-Type") || "";
    if (contentType.includes("application/json")) {
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || "Request failed.");
      }
      return data;
    }

    if (!res.ok) {
      throw new Error("Request failed.");
    }
    return res;
  }

  // ==================== HELPERS ====================
  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDateTime(iso) {
    if (!iso) return "-";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString("en-PK", {
      year: "numeric",
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit"
    });
  }

  function getInitials(name) {
    return String(name || "U")
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join("");
  }

  function statusClass(status) {
    switch (status) {
      case "Pending":
        return "status-pending";
      case "In Progress":
        return "status-in-progress";
      case "Resolved":
        return "status-resolved";
      case "Rejected":
        return "status-rejected";
      default:
        return "status-pending";
    }
  }

  function priorityClass(priority) {
    switch (priority) {
      case "High":
        return "priority-high";
      case "Medium":
        return "priority-medium";
      default:
        return "priority-low";
    }
  }

  function showAlert(el, message) {
    el.textContent = message;
    el.classList.remove("hidden");
  }

  function hideAlert(el) {
    el.textContent = "";
    el.classList.add("hidden");
  }

  function isValidEmail(email) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
  }

  // ==================== DOM REFERENCES ====================
  const appHeader = document.getElementById("appHeader");
  const headerAvatar = document.getElementById("headerAvatar");
  const headerUserName = document.getElementById("headerUserName");
  const headerUserRole = document.getElementById("headerUserRole");
  const logoutBtn = document.getElementById("logoutBtn");

  const authSection = document.getElementById("authSection");
  const studentSection = document.getElementById("studentSection");
  const adminSection = document.getElementById("adminSection");

  const studentAuthHead = document.getElementById("studentAuthHead");
  const adminAuthHead = document.getElementById("adminAuthHead");
  const tabBtns = document.querySelectorAll(".tab-btn");
  const loginSubmitBtn = document.getElementById("loginSubmitBtn");
  const switchToAdminBtn = document.getElementById("switchToAdminBtn");
  const switchToStudentBtn = document.getElementById("switchToStudentBtn");
  const toAdminBar = document.getElementById("toAdminBar");
  const toStudentBar = document.getElementById("toStudentBar");
  const loginForm = document.getElementById("loginForm");
  const loginEmail = document.getElementById("loginEmail");
  const loginPassword = document.getElementById("loginPassword");
  const loginError = document.getElementById("loginError");

  const registerForm = document.getElementById("registerForm");
  const regName = document.getElementById("regName");
  const regNo = document.getElementById("regNo");
  const regDept = document.getElementById("regDept");
  const regEmail = document.getElementById("regEmail");
  const regPassword = document.getElementById("regPassword");
  const registerError = document.getElementById("registerError");
  const registerSuccess = document.getElementById("registerSuccess");

  // Student DOM
  const studentWelcomeMeta = document.getElementById("studentWelcomeMeta");
  const stuTotalCount = document.getElementById("stuTotalCount");
  const stuPendingCount = document.getElementById("stuPendingCount");
  const stuResolvedCount = document.getElementById("stuResolvedCount");
  const complaintForm = document.getElementById("complaintForm");
  const compCategory = document.getElementById("compCategory");
  const compLocation = document.getElementById("compLocation");
  const compPriority = document.getElementById("compPriority");
  const compTitle = document.getElementById("compTitle");
  const compDescription = document.getElementById("compDescription");
  const complaintError = document.getElementById("complaintError");
  const complaintSuccess = document.getElementById("complaintSuccess");
  const stuFilterStatus = document.getElementById("stuFilterStatus");
  const studentComplaintList = document.getElementById("studentComplaintList");

  // Admin DOM
  const exportSqlBtn = document.getElementById("exportSqlBtn");
  const printSummaryBtn = document.getElementById("printSummaryBtn");
  const kpiTotal = document.getElementById("kpiTotal");
  const kpiPending = document.getElementById("kpiPending");
  const kpiProgress = document.getElementById("kpiProgress");
  const kpiResolved = document.getElementById("kpiResolved");
  const kpiRejected = document.getElementById("kpiRejected");
  const categorySummaryBody = document.getElementById("categorySummaryBody");
  const prioritySummaryBody = document.getElementById("prioritySummaryBody");
  const adminSearchInput = document.getElementById("adminSearchInput");
  const adminFilterCategory = document.getElementById("adminFilterCategory");
  const adminFilterStatus = document.getElementById("adminFilterStatus");
  const adminComplaintsTbody = document.getElementById("adminComplaintsTbody");

  // Modal DOM
  const complaintModal = document.getElementById("complaintModal");
  const modalBackdrop = document.getElementById("modalBackdrop");
  const closeModalBtn = document.getElementById("closeModalBtn");
  const modalTrackingCode = document.getElementById("modalTrackingCode");
  const modalTitle = document.getElementById("modalTitle");
  const modalStudent = document.getElementById("modalStudent");
  const modalCategory = document.getElementById("modalCategory");
  const modalLocation = document.getElementById("modalLocation");
  const modalPriority = document.getElementById("modalPriority");
  const modalStatusBadge = document.getElementById("modalStatusBadge");
  const modalDate = document.getElementById("modalDate");
  const modalDescription = document.getElementById("modalDescription");
  const adminUpdateForm = document.getElementById("adminUpdateForm");
  const updateStatusSelect = document.getElementById("updateStatusSelect");
  const updateRemarksInput = document.getElementById("updateRemarksInput");
  const updateError = document.getElementById("updateError");
  const modalHistoryList = document.getElementById("modalHistoryList");

  let activeModalComplaintId = null;
  let selectedLoginRole = "student";

  // ==================== AUTHENTICATION ====================
  function setAuthMode(mode) {
    selectedLoginRole = mode === "admin" ? "admin" : "student";
    hideAlert(loginError);
    hideAlert(registerError);
    hideAlert(registerSuccess);

    if (selectedLoginRole === "admin") {
      studentAuthHead.classList.add("hidden");
      adminAuthHead.classList.remove("hidden");
      registerForm.classList.add("hidden");
      loginForm.classList.remove("hidden");
      toAdminBar.classList.add("hidden");
      toStudentBar.classList.remove("hidden");
      loginEmail.placeholder = "admin@cui.edu.pk";
      loginSubmitBtn.textContent = "Sign In to Admin Portal";
    } else {
      adminAuthHead.classList.add("hidden");
      studentAuthHead.classList.remove("hidden");
      toStudentBar.classList.add("hidden");
      toAdminBar.classList.remove("hidden");
      loginEmail.placeholder = "student@cui.edu.pk";
      loginSubmitBtn.textContent = "Sign In";
    }
  }

  switchToAdminBtn.addEventListener("click", () => setAuthMode("admin"));
  switchToStudentBtn.addEventListener("click", () => {
    setAuthMode("student");
    tabBtns.forEach((b) => b.classList.toggle("active", b.dataset.tab === "loginForm"));
    loginForm.classList.remove("hidden");
    registerForm.classList.add("hidden");
  });

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      tabBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const targetId = btn.dataset.tab;
      loginForm.classList.toggle("hidden", targetId !== "loginForm");
      registerForm.classList.toggle("hidden", targetId !== "registerForm");
      hideAlert(loginError);
      hideAlert(registerError);
      hideAlert(registerSuccess);
    });
  });

  document.querySelectorAll(".toggle-pass-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.target);
      if (!input) return;
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      btn.textContent = isHidden ? "Hide" : "Show";
    });
  });

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert(loginError);

    const email = loginEmail.value.trim().toLowerCase();
    const password = loginPassword.value;

    if (!email || !password) {
      showAlert(loginError, "Please enter both university email and password.");
      return;
    }

    if (!isValidEmail(email)) {
      showAlert(loginError, "Please enter a valid email address.");
      return;
    }

    try {
      const res = await apiFetch("/api/login", {
        method: "POST",
        body: JSON.stringify({ email, password, role: selectedLoginRole })
      });
      setSession(res.token, res.user);
      loginForm.reset();
      await renderApp();
    } catch (err) {
      showAlert(loginError, err.message);
    }
  });

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert(registerError);
    hideAlert(registerSuccess);

    const full_name = regName.value.trim();
    const reg_no = regNo.value.trim().toUpperCase();
    const department = regDept.value.trim();
    const email = regEmail.value.trim().toLowerCase();
    const password = regPassword.value;

    if (!full_name || !reg_no || !department || !email || !password) {
      showAlert(registerError, "All registration fields are required.");
      return;
    }

    if (!isValidEmail(email)) {
      showAlert(registerError, "Please enter a valid university email address.");
      return;
    }

    if (password.length < 6) {
      showAlert(registerError, "Password must be at least 6 characters long.");
      return;
    }

    try {
      const res = await apiFetch("/api/register", {
        method: "POST",
        body: JSON.stringify({ full_name, reg_no, department, email, password })
      });
      registerForm.reset();
      showAlert(registerSuccess, res.message || "Student account created! You can now sign in.");
    } catch (err) {
      showAlert(registerError, err.message);
    }
  });

  logoutBtn.addEventListener("click", async () => {
    try {
      await apiFetch("/api/logout", { method: "POST" });
    } catch (e) {
      // Clear local session regardless
    }
    setSession(null, null);
    setAuthMode("student");
    closeModal();
    await renderApp();
  });

  // ==================== POPULATE CATEGORIES ====================
  async function populateCategories() {
    const data = await apiFetch("/api/categories", { method: "GET" });
    const categories = data.categories || [];

    const prevComp = compCategory.value;
    compCategory.innerHTML = '<option value="">-- Select Facility --</option>';
    categories.forEach((cat) => {
      const opt = document.createElement("option");
      opt.value = String(cat.category_id);
      opt.textContent = cat.name;
      compCategory.appendChild(opt);
    });
    if (prevComp) compCategory.value = prevComp;

    const prevAdmin = adminFilterCategory.value;
    adminFilterCategory.innerHTML = '<option value="All">All Facilities</option>';
    categories.forEach((cat) => {
      const opt = document.createElement("option");
      opt.value = String(cat.category_id);
      opt.textContent = cat.name;
      adminFilterCategory.appendChild(opt);
    });
    if (prevAdmin) adminFilterCategory.value = prevAdmin;
  }

  // ==================== STUDENT COMPLAINTS ====================
  complaintForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert(complaintError);
    hideAlert(complaintSuccess);

    const session = getSession();
    if (!session || session.user.role !== "student") {
      showAlert(complaintError, "Only signed-in students can submit complaints.");
      return;
    }

    const category_id = Number(compCategory.value);
    const location = compLocation.value.trim();
    const priority = compPriority.value;
    const title = compTitle.value.trim();
    const description = compDescription.value.trim();

    if (!category_id || !location || !title || !description) {
      showAlert(complaintError, "Please fill in facility category, location, subject, and description.");
      return;
    }

    if (title.length < 5 || description.length < 10) {
      showAlert(complaintError, "Please provide a clear subject (min 5 characters) and description (min 10 characters).");
      return;
    }

    try {
      const res = await apiFetch("/api/complaints", {
        method: "POST",
        body: JSON.stringify({ category_id, location, priority, title, description })
      });
      complaintForm.reset();
      compPriority.value = "Medium";
      showAlert(complaintSuccess, res.message);
      await renderStudentDashboard(session.user);
    } catch (err) {
      showAlert(complaintError, err.message);
    }
  });

  stuFilterStatus.addEventListener("change", async () => {
    const session = getSession();
    if (session && session.user.role === "student") {
      await renderStudentDashboard(session.user);
    }
  });

  async function renderStudentDashboard(user) {
    studentWelcomeMeta.textContent = `${user.full_name} (${user.reg_no}) — ${user.department}`;

    const allRes = await apiFetch("/api/complaints", { method: "GET" });
    const allMine = allRes.complaints || [];

    stuTotalCount.textContent = String(allMine.length);
    stuPendingCount.textContent = String(
      allMine.filter((c) => c.status === "Pending" || c.status === "In Progress").length
    );
    stuResolvedCount.textContent = String(
      allMine.filter((c) => c.status === "Resolved").length
    );

    const filter = stuFilterStatus.value;
    const filtered =
      filter === "All" ? allMine : allMine.filter((c) => c.status === filter);

    if (!filtered.length) {
      studentComplaintList.innerHTML =
        '<div class="empty-state">No complaints submitted yet. Use the form to report a campus facility issue.</div>';
      return;
    }

    studentComplaintList.innerHTML = filtered
      .map((c) => {
        const remarksHtml = c.admin_remarks
          ? `<div class="complaint-remarks"><strong>Admin Remarks:</strong> ${escapeHtml(c.admin_remarks)}</div>`
          : "";
        return `
          <article class="complaint-item">
            <div class="complaint-top">
              <span class="tracking-chip">${escapeHtml(c.tracking_code)}</span>
              <div>
                <span class="priority-badge ${priorityClass(c.priority)}">${escapeHtml(c.priority)}</span>
                <span class="status-badge ${statusClass(c.status)}">${escapeHtml(c.status)}</span>
              </div>
            </div>
            <h4 class="complaint-title">${escapeHtml(c.title)}</h4>
            <div class="complaint-meta">
              <span><strong>Facility:</strong> ${escapeHtml(c.category_name)}</span>
              <span><strong>Location:</strong> ${escapeHtml(c.location)}</span>
              <span><strong>Submitted:</strong> ${escapeHtml(formatDateTime(c.created_at))}</span>
            </div>
            ${remarksHtml}
            <button type="button" class="btn btn-secondary btn-sm view-detail-btn" data-id="${c.complaint_id}">
              View Details &amp; History
            </button>
          </article>
        `;
      })
      .join("");
  }

  // ==================== ADMIN MANAGEMENT & SUMMARY ====================
  [adminSearchInput, adminFilterCategory, adminFilterStatus].forEach((el) => {
    el.addEventListener("input", () => {
      const session = getSession();
      if (session && session.user.role === "admin") renderAdminTable();
    });
    el.addEventListener("change", () => {
      const session = getSession();
      if (session && session.user.role === "admin") renderAdminTable();
    });
  });

  async function renderAdminSummary() {
    const summary = await apiFetch("/api/summary", { method: "GET" });
    const total = summary.total || 0;
    const statuses = summary.statuses || {};

    kpiTotal.textContent = String(total);
    kpiPending.textContent = String(statuses["Pending"] || 0);
    kpiProgress.textContent = String(statuses["In Progress"] || 0);
    kpiResolved.textContent = String(statuses["Resolved"] || 0);
    kpiRejected.textContent = String(statuses["Rejected"] || 0);

    categorySummaryBody.innerHTML = (summary.by_category || [])
      .map((cat) => {
        const pct = total ? Math.round((cat.count / total) * 100) : 0;
        return `
          <div class="bar-row">
            <div class="bar-head">
              <span>${escapeHtml(cat.name)}</span>
              <span>${cat.count} (${pct}%)</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width: ${pct}%"></div>
            </div>
          </div>
        `;
      })
      .join("");

    const priorities = ["High", "Medium", "Low"];
    const byPrio = summary.by_priority || {};
    const resolved = statuses["Resolved"] || 0;
    const resolutionRate = total ? Math.round((resolved / total) * 100) : 0;

    prioritySummaryBody.innerHTML =
      priorities
        .map((p) => {
          const count = byPrio[p] || 0;
          const pct = total ? Math.round((count / total) * 100) : 0;
          return `
            <div class="bar-row">
              <div class="bar-head">
                <span>${p} Priority</span>
                <span>${count} (${pct}%)</span>
              </div>
              <div class="bar-track">
                <div class="bar-fill" style="width: ${pct}%"></div>
              </div>
            </div>
          `;
        })
        .join("") +
      `
      <div class="bar-row" style="margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border);">
        <div class="bar-head">
          <span>Overall Resolution Rate</span>
          <span>${resolved}/${total} (${resolutionRate}%)</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill green" style="width: ${resolutionRate}%"></div>
        </div>
      </div>
      `;
  }

  async function renderAdminTable() {
    const params = new URLSearchParams();
    if (adminFilterCategory.value !== "All") {
      params.set("category_id", adminFilterCategory.value);
    }
    if (adminFilterStatus.value !== "All") {
      params.set("status", adminFilterStatus.value);
    }
    if (adminSearchInput.value.trim()) {
      params.set("q", adminSearchInput.value.trim());
    }

    const qs = params.toString();
    const data = await apiFetch(`/api/complaints${qs ? "?" + qs : ""}`, { method: "GET" });
    const rows = data.complaints || [];

    if (!rows.length) {
      adminComplaintsTbody.innerHTML =
        '<tr><td colspan="8" class="empty-state">No complaint records found.</td></tr>';
      return;
    }

    adminComplaintsTbody.innerHTML = rows
      .map((c) => `
        <tr>
          <td><span class="tracking-chip">${escapeHtml(c.tracking_code)}</span></td>
          <td>
            <strong>${escapeHtml(c.student_name)}</strong><br />
            <span class="muted">${escapeHtml(c.student_reg_no)}</span>
          </td>
          <td>${escapeHtml(c.category_name)}</td>
          <td>
            <strong>${escapeHtml(c.title)}</strong><br />
            <span class="muted">${escapeHtml(c.location)}</span>
          </td>
          <td><span class="priority-badge ${priorityClass(c.priority)}">${escapeHtml(c.priority)}</span></td>
          <td><span class="status-badge ${statusClass(c.status)}">${escapeHtml(c.status)}</span></td>
          <td>${escapeHtml(formatDateTime(c.created_at))}</td>
          <td>
            <button type="button" class="btn btn-primary btn-sm view-detail-btn" data-id="${c.complaint_id}">
              Manage
            </button>
          </td>
        </tr>
      `)
      .join("");
  }

  async function renderAdminDashboard() {
    await Promise.all([renderAdminSummary(), renderAdminTable()]);
  }

  exportSqlBtn.addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/export-sql", { method: "GET" });
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "campus_complaints_export.sql";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      window.alert(err.message);
    }
  });

  printSummaryBtn.addEventListener("click", () => {
    window.print();
  });

  // ==================== MODAL: VIEW & ADMIN UPDATE ====================
  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".view-detail-btn");
    if (!btn) return;
    openModal(Number(btn.dataset.id));
  });

  async function openModal(complaintId) {
    const session = getSession();
    if (!session) return;

    try {
      const data = await apiFetch(`/api/complaints/${complaintId}`, { method: "GET" });
      const complaint = data.complaint;
      const historyRows = data.history || [];

      activeModalComplaintId = complaintId;
      modalTrackingCode.textContent = complaint.tracking_code;
      modalTitle.textContent = complaint.title;
      modalStudent.textContent = `${complaint.student_name} (${complaint.student_reg_no})`;
      modalCategory.textContent = complaint.category_name;
      modalLocation.textContent = complaint.location;
      modalPriority.textContent = complaint.priority;
      modalDate.textContent = formatDateTime(complaint.created_at);
      modalDescription.textContent = complaint.description;

      modalStatusBadge.textContent = complaint.status;
      modalStatusBadge.className = `status-badge ${statusClass(complaint.status)}`;

      hideAlert(updateError);
      if (session.user.role === "admin") {
        adminUpdateForm.classList.remove("hidden");
        updateStatusSelect.value = complaint.status;
        updateRemarksInput.value = complaint.admin_remarks || "";
      } else {
        adminUpdateForm.classList.add("hidden");
      }

      modalHistoryList.innerHTML = historyRows.length
        ? historyRows
            .map(
              (h) => `
            <li>
              <strong>${escapeHtml(h.old_status)} &rarr; ${escapeHtml(h.new_status)}</strong>
              by ${escapeHtml(h.changed_by)}
              <div class="history-time">${escapeHtml(formatDateTime(h.changed_at))}</div>
              <div>${escapeHtml(h.remarks || "-")}</div>
            </li>
          `
            )
            .join("")
        : "<li>No history recorded.</li>";

      complaintModal.classList.remove("hidden");
    } catch (err) {
      window.alert(err.message);
    }
  }

  function closeModal() {
    activeModalComplaintId = null;
    complaintModal.classList.add("hidden");
  }

  closeModalBtn.addEventListener("click", closeModal);
  modalBackdrop.addEventListener("click", closeModal);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !complaintModal.classList.contains("hidden")) {
      closeModal();
    }
  });

  adminUpdateForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert(updateError);

    const session = getSession();
    if (!session || session.user.role !== "admin" || !activeModalComplaintId) return;

    const status = updateStatusSelect.value;
    const remarks = updateRemarksInput.value.trim();

    if (!remarks) {
      showAlert(updateError, "Please enter administrator remarks explaining this update.");
      return;
    }

    try {
      await apiFetch(`/api/complaints/${activeModalComplaintId}/status`, {
        method: "PUT",
        body: JSON.stringify({ status, remarks })
      });
      await openModal(activeModalComplaintId);
      await renderAdminDashboard();
    } catch (err) {
      showAlert(updateError, err.message);
    }
  });

  // ==================== APP ROUTER ====================
  async function renderApp() {
    try {
      await populateCategories();
    } catch (e) {
      // Ignore if server unavailable
    }

    const session = getSession();
    if (!session || !session.user) {
      appHeader.classList.add("hidden");
      authSection.classList.remove("hidden");
      studentSection.classList.add("hidden");
      adminSection.classList.add("hidden");
      return;
    }

    appHeader.classList.remove("hidden");
    authSection.classList.add("hidden");
    headerAvatar.textContent = getInitials(session.user.full_name);
    headerUserName.textContent = session.user.full_name;
    headerUserRole.textContent = session.user.role;

    try {
      if (session.user.role === "admin") {
        studentSection.classList.add("hidden");
        adminSection.classList.remove("hidden");
        await renderAdminDashboard();
      } else {
        adminSection.classList.add("hidden");
        studentSection.classList.remove("hidden");
        await renderStudentDashboard(session.user);
      }
    } catch (err) {
      // Handled by apiFetch on 401
    }
  }

  renderApp();
})();
