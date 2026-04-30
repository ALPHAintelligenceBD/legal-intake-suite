const dashboardState = {
    firmSlug: "test-firm",
    leads: [],
    filtered: [],
    selectedLeadId: "",
    detail: null,
    config: null,
    sortKey: "created_at",
    sortDir: "desc",
    detailSection: "summary",
};

const ESCALATION_CATEGORIES = ["HIGH_VALUE", "SEVERITY", "TIME_CRITICAL"];
const el = {};

document.addEventListener("DOMContentLoaded", () => {
    bindElements();
    bindEvents();
    reloadAll();
});

function bindElements() {
    el.firmSlug = document.getElementById("firmSlug");
    el.statusFilter = document.getElementById("statusFilter");
    el.bucketFilter = document.getElementById("bucketFilter");
    el.refreshBtn = document.getElementById("refreshBtn");
    el.settingsBtn = document.getElementById("settingsBtn");
    el.leadRows = document.getElementById("leadRows");
    el.detailBody = document.getElementById("detailBody");
    el.statusBanner = document.getElementById("statusBanner");
    el.settingsPane = document.getElementById("settingsPane");
    el.settingsForm = document.getElementById("settingsForm");
    el.closeSettingsBtn = document.getElementById("closeSettingsBtn");
    el.cfgSchedulingLink = document.getElementById("cfgSchedulingLink");
    el.cfgEmails = document.getElementById("cfgEmails");
    el.cfgQualified = document.getElementById("cfgQualified");
    el.cfgBorderline = document.getElementById("cfgBorderline");
    el.cfgMaxEmails = document.getElementById("cfgMaxEmails");
    el.cfgCadence = document.getElementById("cfgCadence");
    el.escalationToggles = document.getElementById("escalationToggles");
}

function bindEvents() {
    el.refreshBtn.addEventListener("click", reloadAll);
    el.settingsBtn.addEventListener("click", () => el.settingsPane.classList.remove("hidden"));
    el.closeSettingsBtn.addEventListener("click", () => el.settingsPane.classList.add("hidden"));
    el.statusFilter.addEventListener("change", applyFiltersAndRender);
    el.bucketFilter.addEventListener("change", applyFiltersAndRender);
    el.firmSlug.addEventListener("change", reloadAll);
    el.settingsForm.addEventListener("submit", saveConfig);

    document.querySelectorAll("th[data-sort]").forEach((th) => {
        th.addEventListener("click", () => {
            const key = th.getAttribute("data-sort");
            if (dashboardState.sortKey === key) {
                dashboardState.sortDir = dashboardState.sortDir === "asc" ? "desc" : "asc";
            } else {
                dashboardState.sortKey = key;
                dashboardState.sortDir = "asc";
            }
            applyFiltersAndRender();
        });
    });
}

async function reloadAll() {
    dashboardState.firmSlug = el.firmSlug.value.trim() || "test-firm";
    banner("Loading dashboard...", false, true);
    await Promise.all([loadLeads(), loadConfig()]);
    applyFiltersAndRender();
    if (dashboardState.selectedLeadId) {
        await loadLeadDetail(dashboardState.selectedLeadId);
    }
    banner("Dashboard loaded.");
}

async function loadLeads() {
    const data = await requestJSON(`/api/dashboard/leads?firm_slug=${encodeURIComponent(dashboardState.firmSlug)}&page=1&page_size=200`);
    dashboardState.leads = data.leads || [];
}

async function loadConfig() {
    dashboardState.config = await requestJSON(`/api/dashboard/config?firm_slug=${encodeURIComponent(dashboardState.firmSlug)}`);
    renderConfig();
}

function applyFiltersAndRender() {
    const status = el.statusFilter.value;
    const bucket = el.bucketFilter.value;
    let rows = [...dashboardState.leads];
    if (status) rows = rows.filter((l) => l.status === status);
    if (bucket) rows = rows.filter((l) => l.score_bucket === bucket);
    rows.sort(sorter(dashboardState.sortKey, dashboardState.sortDir));
    dashboardState.filtered = rows;
    renderKpis();
    renderLeadTable();
}

function renderKpis() {
    const total = dashboardState.leads.length;
    const qualified = dashboardState.leads.filter((l) => l.score_bucket === "qualified").length;
    const qualifiedPct = total ? Math.round((qualified / total) * 100) : 0;
    const borderline = dashboardState.leads.filter((l) => l.score_bucket === "borderline").length;
    const escalations = dashboardState.leads.filter((l) => (l.escalation_flags || []).length > 0 || l.urgency_level === "urgent" || l.urgency_level === "critical").length;
    animateNumber(document.querySelector("[data-kpi='total']"), total);
    animateNumber(document.querySelector("[data-kpi='qualified_pct']"), qualifiedPct, "%");
    animateNumber(document.querySelector("[data-kpi='borderline']"), borderline);
    animateNumber(document.querySelector("[data-kpi='escalations']"), escalations);
}

function renderLeadTable() {
    if (!dashboardState.filtered.length) {
        el.leadRows.innerHTML = `<tr><td colspan="7">No leads found.</td></tr>`;
        return;
    }
    el.leadRows.innerHTML = dashboardState.filtered.map((lead) => {
        const urgencyClass = lead.urgency_level === "critical" ? "critical" : lead.urgency_level === "urgent" ? "urgent" : "";
        const activeClass = lead.lead_id === dashboardState.selectedLeadId ? "active-row" : "";
        return `<tr class="${activeClass}" data-lead-id="${escapeHtml(lead.lead_id)}">
            <td>${escapeHtml(lead.lead_id)}</td>
            <td>${escapeHtml((lead.case_type || "").replaceAll("_", " "))}</td>
            <td><span class="status-pill">${escapeHtml(lead.status || "-")}</span></td>
            <td class="mono">${escapeHtml(String(lead.score_total ?? "-"))}</td>
            <td><span class="bucket ${escapeHtml(lead.score_bucket || "")}">${escapeHtml(lead.score_bucket || "-")}</span></td>
            <td><span class="status-pill ${urgencyClass}">${escapeHtml(lead.urgency_level || "normal")}</span></td>
            <td>${escapeHtml(formatDate(lead.created_at))}</td>
        </tr>`;
    }).join("");

    el.leadRows.querySelectorAll("tr[data-lead-id]").forEach((row) => {
        row.addEventListener("click", async () => {
            const leadId = row.getAttribute("data-lead-id");
            dashboardState.selectedLeadId = leadId;
            renderLeadTable();
            await loadLeadDetail(leadId);
        });
    });
}

async function loadLeadDetail(leadId) {
    try {
        el.detailBody.innerHTML = `<div class="skeleton" style="height:160px;"></div>`;
        dashboardState.detail = await requestJSON(`/api/dashboard/lead/${encodeURIComponent(leadId)}`);
        dashboardState.detailSection = "summary";
        renderLeadDetail();
    } catch (err) {
        banner(err.message, true);
    }
}

function renderLeadDetail() {
    const d = dashboardState.detail;
    if (!d) {
        el.detailBody.innerHTML = `<p class="helper">Select a lead from the table.</p>`;
        return;
    }
    const scoreRows = d.score_breakdown ? Object.entries(d.score_breakdown).map(([key, score]) => {
        const max = key === "injury" || key === "liability" ? 25 : key === "timeliness" ? 20 : 15;
        const pct = Math.max(0, Math.min(100, Math.round((score / max) * 100)));
        return `<div class="score-row"><div class="meta"><span>${escapeHtml(key)}</span><span class="mono">${escapeHtml(String(score))}/${max}</span></div><div class="score-track"><div class="score-fill" style="width:${pct}%"></div></div></div>`;
    }).join("") : `<p class="helper">No score breakdown yet.</p>`;

    const sectionNav = ["summary", "key_facts", "injury_detail", "missing_items", "documents", "transcript"]
        .map((name) => `<button type="button" data-section="${name}" class="${dashboardState.detailSection === name ? "active" : ""}">${name.replaceAll("_", " ")}</button>`)
        .join("");

    el.detailBody.innerHTML = `
        <div class="detail-head">
            <div>
                <p class="mono" style="margin:0;">${escapeHtml(d.lead_id)}</p>
                <p class="helper" style="margin-top:2px;">${escapeHtml((d.case_type || "").replaceAll("_", " "))}</p>
            </div>
            <div><span class="bucket ${escapeHtml(d.score_bucket || "")}">${escapeHtml(d.score_bucket || "pending")}</span></div>
        </div>
        <div class="score-bars">${scoreRows}</div>
        <div class="drawer-section">
            <p class="field-label">Escalations</p>
            ${(d.escalation_flags || []).length
                ? (d.escalation_flags || []).map((f) => `<span class="chip warn">${escapeHtml(f)}</span>`).join("")
                : `<span class="chip">None</span>`}
        </div>
        <div class="drawer-section">
            <p class="field-label">Memo Sections</p>
            <div class="section-nav">${sectionNav}</div>
            <div class="doc-item" id="memoSectionBody"></div>
        </div>
    `;

    el.detailBody.querySelectorAll("[data-section]").forEach((btn) => {
        btn.addEventListener("click", () => {
            dashboardState.detailSection = btn.getAttribute("data-section");
            renderLeadDetail();
        });
    });
    renderMemoSection();
}

function renderMemoSection() {
    const body = document.getElementById("memoSectionBody");
    if (!body) return;
    const memo = dashboardState.detail?.memo || {};
    const section = dashboardState.detailSection;
    const value = memo[section];
    if (section === "documents") {
        const docs = Array.isArray(value) ? value : [];
        body.innerHTML = docs.length
            ? docs.map((doc) => `<div class="doc-item"><strong>${escapeHtml(doc.filename || "document")}</strong><p class="helper">${escapeHtml(doc.summary || "")}</p></div>`).join("")
            : `<p class="helper">No documents attached.</p>`;
        return;
    }
    if (section === "transcript") {
        const messages = Array.isArray(value) ? value : [];
        body.innerHTML = messages.length
            ? messages.map((msg) => `<div class="timeline-item"><strong>${escapeHtml(msg.role || "user")}</strong><p>${escapeHtml(msg.content || "")}</p></div>`).join("")
            : `<p class="helper">Transcript not available.</p>`;
        return;
    }
    if (section === "missing_items") {
        const items = Array.isArray(value) ? value : [];
        body.innerHTML = items.length
            ? items.map((item) => `<span class="chip warn">${escapeHtml(String(item))}</span>`).join("")
            : `<span class="chip">No missing essentials</span>`;
        return;
    }
    if (value && typeof value === "object") {
        body.innerHTML = Object.entries(value)
            .map(([k, v]) => `<p><strong>${escapeHtml(k.replaceAll("_", " "))}:</strong> ${escapeHtml(String(v))}</p>`)
            .join("");
        return;
    }
    body.innerHTML = `<p>${escapeHtml(String(value || "No data available."))}</p>`;
}

function renderConfig() {
    const cfg = dashboardState.config;
    if (!cfg) return;
    el.cfgSchedulingLink.value = cfg.scheduling_link || "";
    el.cfgEmails.value = (cfg.notification_emails || []).join(", ");
    el.cfgQualified.value = cfg.score_threshold_qualified ?? 70;
    el.cfgBorderline.value = cfg.score_threshold_borderline ?? 40;
    el.cfgMaxEmails.value = cfg.followup_max_emails ?? 3;
    el.cfgCadence.value = (cfg.followup_cadence_days || [0, 3, 7]).join(", ");
    const active = new Set(cfg.active_escalation_categories || []);
    el.escalationToggles.innerHTML = ESCALATION_CATEGORIES
        .map((cat) => `<button type="button" class="toggle ${active.has(cat) ? "active" : ""}" data-escalation="${cat}">${cat}</button>`)
        .join("");
    el.escalationToggles.querySelectorAll("[data-escalation]").forEach((btn) => {
        btn.addEventListener("click", () => btn.classList.toggle("active"));
    });
}

async function saveConfig(event) {
    event.preventDefault();
    const activeCats = [...el.escalationToggles.querySelectorAll("[data-escalation].active")]
        .map((node) => node.getAttribute("data-escalation"));
    const payload = {
        scheduling_link: el.cfgSchedulingLink.value.trim() || null,
        notification_emails: splitCsv(el.cfgEmails.value),
        score_threshold_qualified: Number(el.cfgQualified.value),
        score_threshold_borderline: Number(el.cfgBorderline.value),
        followup_max_emails: Number(el.cfgMaxEmails.value),
        followup_cadence_days: splitCsv(el.cfgCadence.value).map((x) => Number(x)).filter((x) => !Number.isNaN(x)),
        active_escalation_categories: activeCats,
    };
    try {
        banner("Saving settings...", false, true);
        dashboardState.config = await requestJSON(`/api/dashboard/config?firm_slug=${encodeURIComponent(dashboardState.firmSlug)}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        renderConfig();
        banner("Settings saved.");
    } catch (err) {
        banner(err.message, true);
    }
}

function animateNumber(node, target, suffix = "") {
    if (!node) return;
    const clean = Number(String(node.textContent).replace(/[^\d.-]/g, "")) || 0;
    const end = Number(target) || 0;
    const frames = 22;
    const step = (end - clean) / frames;
    let frame = 0;
    const timer = setInterval(() => {
        frame += 1;
        const val = frame >= frames ? end : clean + step * frame;
        node.textContent = `${Math.round(val)}${suffix}`;
        if (frame >= frames) clearInterval(timer);
    }, 16);
}

function sorter(key, dir) {
    return (a, b) => {
        const av = a[key] ?? "";
        const bv = b[key] ?? "";
        if (typeof av === "number" || typeof bv === "number") {
            return dir === "asc" ? Number(av) - Number(bv) : Number(bv) - Number(av);
        }
        return dir === "asc"
            ? String(av).localeCompare(String(bv))
            : String(bv).localeCompare(String(av));
    };
}

function splitCsv(value) {
    return String(value || "")
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean);
}

async function requestJSON(url, options) {
    const response = await fetch(url, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
    return data;
}

function formatDate(raw) {
    if (!raw) return "-";
    const date = new Date(raw);
    if (Number.isNaN(date.getTime())) return raw;
    return date.toLocaleString();
}

function banner(text, error = false, sticky = false) {
    el.statusBanner.classList.remove("hidden");
    el.statusBanner.classList.toggle("error", error);
    el.statusBanner.textContent = text;
    if (!sticky) {
        window.clearTimeout(banner.tid);
        banner.tid = window.setTimeout(() => el.statusBanner.classList.add("hidden"), 2200);
    }
}

function escapeHtml(value) {
    return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll("\"", "&quot;")
        .replaceAll("'", "&#39;");
}
