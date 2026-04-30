const MILESTONES = [
    "Case Type",
    "Incident Facts",
    "Injury",
    "Insurance",
    "Contact",
    "Follow-up Chat",
    "Finish",
];

const FACT_LABELS = {
    case_type: "Case Type",
    opponent_name: "Opponent",
    incident_date: "Incident Date",
    incident_state: "State",
    injury_status: "Injury",
    treatment_type: "Treatment",
    other_insurance_status: "Insurance",
    other_insurer_name: "Insurer",
    police_report_status: "Police Report",
    prior_attorney_status: "Prior Attorney",
    contact_email: "Email",
    contact_phone: "Phone",
};

const US_STATES = [
    "", "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL",
    "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE",
    "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD",
    "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC",
];

const state = {
    phase: "prestart",
    token: "",
    leadId: "",
    templateId: "",
    currentStepId: "",
    currentStep: null,
    currentQuestion: null,
    completionPct: 0,
    chatTotal: 0,
    chatAnswered: 0,
    formData: {},
    renderedFields: [],
    messages: [],
    docs: [],
    finishData: null,
    opponentPrompted: false,
};

const el = {};

document.addEventListener("DOMContentLoaded", () => {
    bindEls();
    bindEvents();
    render();
});

function bindEls() {
    el.milestones = document.getElementById("milestones");
    el.progressFill = document.getElementById("progressFill");
    el.progressValue = document.getElementById("progressValue");
    el.progressNote = document.getElementById("progressNote");
    el.statusBanner = document.getElementById("statusBanner");
    el.startPane = document.getElementById("startPane");
    el.formPane = document.getElementById("formPane");
    el.chatPane = document.getElementById("chatPane");
    el.postPane = document.getElementById("postPane");
    el.finishPane = document.getElementById("finishPane");
    el.startForm = document.getElementById("startForm");
    el.firmSlug = document.getElementById("firmSlug");
    el.stepForm = document.getElementById("stepForm");
    el.formTitle = document.getElementById("formTitle");
    el.formHelper = document.getElementById("formHelper");
    el.chatCounter = document.getElementById("chatCounter");
    el.chatResponseForm = document.getElementById("chatResponseForm");
    el.conversation = document.getElementById("conversation");
    el.postForm = document.getElementById("postForm");
    el.postOpponent = document.getElementById("postOpponent");
    el.postNotes = document.getElementById("postNotes");
    el.finishSummary = document.getElementById("finishSummary");
    el.finishEarlyBtn = document.getElementById("finishEarlyBtn");
    el.docUpload = document.getElementById("docUpload");
    el.docList = document.getElementById("docList");
    el.factsList = document.getElementById("factsList");
}

function bindEvents() {
    el.startForm.addEventListener("submit", startIntake);
    el.stepForm.addEventListener("submit", submitCurrentStep);
    el.stepForm.addEventListener("change", applyVisibility);
    el.chatResponseForm.addEventListener("submit", submitChat);
    el.finishEarlyBtn.addEventListener("click", () => {
        state.phase = "post";
        state.completionPct = Math.max(state.completionPct, 90);
        banner("Intake complete. Add optional details before final submit.");
        render();
    });
    el.postForm.addEventListener("submit", finalizeIntake);
    el.docUpload.addEventListener("change", uploadDocument);
}

async function startIntake(event) {
    event.preventDefault();
    const form = new FormData(el.startForm);
    const caseType = form.get("case_type");
    const firmSlug = el.firmSlug.value.trim();
    if (!caseType || !firmSlug) {
        banner("Firm slug and case type are required.", true);
        return;
    }

    try {
        banner("Starting intake...", false, true);
        const started = await requestJSON("/api/lead/start", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                firm_slug: firmSlug,
                case_type: caseType,
                source: "website",
            }),
        });

        state.phase = "form";
        state.token = started.session_token;
        state.leadId = started.lead_id;
        state.templateId = started.template_id;
        state.currentStepId = started.initial_step.step_id;
        state.currentStep = started.initial_step.step_definition;
        state.completionPct = started.completion_pct || 0;
        state.formData.case_type = caseType;
        render();

        await submitStep({ case_type: caseType }, state.currentStepId, true);
    } catch (err) {
        banner(err.message, true);
    }
}

async function submitCurrentStep(event) {
    event.preventDefault();
    const payload = collectStepPayload(true);
    if (payload.error) {
        banner(payload.error, true);
        return;
    }
    await submitStep(payload.fields, state.currentStepId, false);
}

async function submitStep(fields, stepId, silent) {
    try {
        const result = await requestJSON("/api/lead/form", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                session_token: state.token,
                step_id: stepId,
                fields,
            }),
        });

        Object.assign(state.formData, fields);
        state.completionPct = result.completion_pct || state.completionPct;

        if (result.action === "show_step") {
            state.phase = "form";
            state.currentStepId = result.step_id;
            state.currentStep = result.step_definition;
            if (!silent) banner("Saved. Continue.");
        } else if (result.action === "start_chat") {
            state.phase = "chat";
            state.currentStep = null;
            state.currentStepId = "";
            state.currentQuestion = result.metadata?.question || null;
            state.chatTotal = result.metadata?.total_questions || 0;
            state.chatAnswered = 0;
            if (result.metadata?.assistant_message) {
                addMessage("assistant", result.metadata.assistant_message);
            } else if (state.currentQuestion?.question_text) {
                addMessage("assistant", state.currentQuestion.question_text);
            }
            banner("Form complete. Follow-up chat started.");
        } else if (result.action === "finish") {
            state.phase = "post";
        }

        render();
    } catch (err) {
        banner(err.message, true);
    }
}

async function submitChat(event) {
    event.preventDefault();
    if (!state.currentQuestion) return;

    const q = state.currentQuestion;
    const payload = {
        session_token: state.token,
        question_id: q.id,
    };
    let display = "";

    if (q.response_type === "free_text") {
        const text = (document.getElementById("chatText")?.value || "").trim();
        if (!text) return banner("Please enter a response.", true);
        payload.message = text;
        display = text;
    } else if (q.response_type === "buttons") {
        const selected = document.getElementById("selectedValue")?.value || "";
        if (!selected) return banner("Please choose an option.", true);
        payload.selected_value = selected;
        payload.message = selected;
        const subText = (document.getElementById("chatSubInput")?.value || "").trim();
        if (subText) payload.message = subText;
        display = humanOptionLabel(q, selected) || payload.message;
        if (q.extract_fields?.[0]) state.formData[q.extract_fields[0]] = selected;
    } else if (q.response_type === "checkboxes") {
        const selected = [...document.querySelectorAll("input[name='chat_checks']:checked")]
            .map((item) => item.value);
        if (!selected.length) return banner("Choose at least one option.", true);
        payload.selected_values = selected;
        payload.message = selected.join(", ");
        display = selected.map((v) => humanOptionLabel(q, v) || v).join(", ");
        if (q.extract_fields?.[0]) state.formData[q.extract_fields[0]] = payload.message;
    } else {
        return banner("Unsupported question type.", true);
    }

    addMessage("user", display);
    renderConversation();

    try {
        const result = await requestJSON("/api/lead/message", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (result.extracted_fields) Object.assign(state.formData, result.extracted_fields);
        state.completionPct = result.completion_pct || state.completionPct;
        state.chatAnswered += 1;

        if (result.is_complete) {
            state.phase = "post";
            state.currentQuestion = null;
            state.completionPct = Math.max(state.completionPct, 90);
            banner("Intake complete. Add optional details.");
        } else {
            state.currentQuestion = result.question || null;
            if (result.assistant_message) addMessage("assistant", result.assistant_message);
            else if (state.currentQuestion?.question_text) addMessage("assistant", state.currentQuestion.question_text);
            banner("Saved.");
        }
        render();
    } catch (err) {
        banner(err.message, true);
    }
}

async function finalizeIntake(event) {
    event.preventDefault();
    const opponent = el.postOpponent.value.trim();
    const notes = el.postNotes.value.trim();
    const docChecks = [...el.postForm.querySelectorAll("input[type='checkbox']:checked")]
        .map((node) => node.value);
    if (opponent) state.formData.opponent_name = opponent;

    const msgParts = [];
    if (opponent) msgParts.push(`Opponent: ${opponent}`);
    if (notes) msgParts.push(`Additional notes: ${notes}`);
    if (docChecks.length) msgParts.push(`Available docs: ${docChecks.join(", ")}`);

    try {
        banner("Finalizing intake...", false, true);
        if (msgParts.length) {
            await requestJSON("/api/lead/message", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    session_token: state.token,
                    question_id: "post_intake_details",
                    message: msgParts.join(" | "),
                }),
            });
        }
        state.finishData = await requestJSON(`/api/lead/${state.leadId}/finish`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_token: state.token }),
        });
        state.phase = "finished";
        state.completionPct = 100;
        banner("Intake submitted.");
        render();
    } catch (err) {
        banner(err.message, true);
    }
}

async function uploadDocument(event) {
    const file = event.target.files[0];
    if (!file) return;
    if (!state.leadId) return banner("Start intake first.", true);
    const ext = file.name.split(".").pop().toLowerCase();
    if (!["pdf", "jpg", "jpeg", "png"].includes(ext)) return banner("Only PDF/JPG/JPEG/PNG allowed.", true);
    if (file.size > 10 * 1024 * 1024) return banner("File exceeds 10MB.", true);

    const form = new FormData();
    form.append("file", file);
    try {
        const doc = await requestJSON(`/api/lead/upload/${state.leadId}`, { method: "POST", body: form });
        state.docs.push(doc);
        addMessage("assistant", `Document received: ${doc.original_filename}`);
        banner("Document uploaded.");
        render();
    } catch (err) {
        banner(err.message, true);
    } finally {
        event.target.value = "";
    }
}

function render() {
    renderMilestones();
    renderProgress();
    el.startPane.classList.toggle("hidden", state.phase !== "prestart");
    el.formPane.classList.toggle("hidden", state.phase !== "form");
    el.chatPane.classList.toggle("hidden", !(state.phase === "chat" || state.phase === "post"));
    el.postPane.classList.toggle("hidden", state.phase !== "post");
    el.finishPane.classList.toggle("hidden", state.phase !== "finished");
    renderForm();
    renderConversation();
    renderChatQuestion();
    renderFacts();
    renderDocs();
    renderFinish();
}

function renderMilestones() {
    const active = activeMilestone();
    el.milestones.innerHTML = MILESTONES.map((name, i) => {
        let cls = "milestone";
        if (i < active) cls += " complete";
        if (i === active) cls += " active";
        return `<div class="${cls}">${escapeHtml(name)}</div>`;
    }).join("");
}

function renderProgress() {
    let pct = state.completionPct || 0;
    if (state.phase === "post") pct = Math.max(pct, 90);
    if (state.phase === "finished") pct = 100;
    el.progressFill.style.width = `${pct}%`;
    el.progressValue.textContent = `${Math.round(pct)}%`;
    if (state.phase === "chat" || state.phase === "post") {
        const remaining = Math.max(state.chatTotal - state.chatAnswered, 0);
        el.progressNote.textContent = `Follow-up chat active. ${remaining} questions remaining.`;
    } else if (state.phase === "finished") {
        el.progressNote.textContent = "Completed.";
    } else {
        el.progressNote.textContent = "Form 60% / Follow-up Chat 40%";
    }
}

function renderForm() {
    if (state.phase !== "form" || !state.currentStep) return;
    const fields = [...(state.currentStep.fields || [])];
    if (!state.opponentPrompted && detectStepMilestone(state.currentStep) === 1) {
        fields.push({ key: "opponent_name", type: "text", label: "Opponent / At-Fault Party (optional)", required: false });
        state.opponentPrompted = true;
    }
    state.renderedFields = fields;
    el.formTitle.textContent = state.currentStep.title || "Step";
    el.formHelper.textContent = "Form first. Chat follows after contact details.";
    el.stepForm.innerHTML = `${fields.map(renderField).join("")}<button class="btn btn-primary" type="submit">Continue</button>`;
    applyVisibility();
}

function renderField(field) {
    const value = state.formData[field.key] || "";
    const required = field.required ? " *" : "";
    const showIf = field.show_if ? ` data-show-if='${JSON.stringify(field.show_if)}'` : "";
    let inputHtml = "";
    if (field.type === "single_select") {
        inputHtml = `<div class="choice-row">${(field.options || []).map((opt) => `
            <label class="choice-pill">
                <input type="radio" name="${field.key}" value="${escapeHtml(opt.value)}" ${value === opt.value ? "checked" : ""}>
                ${escapeHtml(opt.label)}
            </label>`).join("")}</div>`;
    } else if (field.type === "us_state_select") {
        inputHtml = `<select name="${field.key}">${US_STATES.map((abbr) => `<option value="${abbr}" ${abbr === value ? "selected" : ""}>${abbr || "Select a state"}</option>`).join("")}</select>`;
    } else if (field.type === "textarea") {
        inputHtml = `<textarea name="${field.key}" rows="4">${escapeHtml(value)}</textarea>`;
    } else {
        const type = field.type === "email" ? "email" : field.type === "phone" ? "tel" : field.type === "date" ? "date" : "text";
        inputHtml = `<input type="${type}" name="${field.key}" value="${escapeHtml(value)}">`;
    }
    if (field.allow_unsure && field.unsure_key) {
        inputHtml += `<label class="helper"><input type="checkbox" name="${field.unsure_key}" value="true" ${state.formData[field.unsure_key] === "true" ? "checked" : ""}> I'm not sure right now</label>`;
    }
    return `<label class="field step-field" data-field-key="${field.key}"${showIf}><span class="field-label">${escapeHtml(field.label || field.key)}${required}</span>${inputHtml}</label>`;
}

function collectStepPayload(validate) {
    const fields = {};
    let error = "";
    for (const field of state.renderedFields) {
        const wrapper = el.stepForm.querySelector(`[data-field-key="${field.key}"]`);
        if (wrapper?.classList.contains("hidden")) continue;
        let value = "";
        if (field.type === "single_select") value = el.stepForm.querySelector(`input[name="${field.key}"]:checked`)?.value || "";
        else if (field.type === "textarea") value = el.stepForm.querySelector(`textarea[name="${field.key}"]`)?.value.trim() || "";
        else value = el.stepForm.querySelector(`[name="${field.key}"]`)?.value.trim() || "";
        const unsure = field.unsure_key ? !!el.stepForm.querySelector(`input[name="${field.unsure_key}"]`)?.checked : false;
        if (field.allow_unsure && field.unsure_key && unsure) fields[field.unsure_key] = "true";
        else if (value) fields[field.key] = value;
        if (validate && field.required && !unsure && !value && !error) error = `${field.label || field.key} is required.`;
    }
    return { fields, error };
}

function applyVisibility() {
    const preview = collectStepPayload(false).fields;
    el.stepForm.querySelectorAll("[data-show-if]").forEach((node) => {
        const condition = JSON.parse(node.getAttribute("data-show-if"));
        node.classList.toggle("hidden", !matches(condition, preview));
    });
}

function matches(condition, fields) {
    const actual = fields[condition.field] || state.formData[condition.field];
    if (condition.op === "eq") return actual === condition.value;
    if (condition.op === "neq") return actual !== condition.value;
    if (condition.op === "in") return (Array.isArray(condition.value) ? condition.value : [condition.value]).includes(actual);
    if (condition.op === "not_in") return !(Array.isArray(condition.value) ? condition.value : [condition.value]).includes(actual);
    return true;
}

function renderConversation() {
    el.conversation.innerHTML = state.messages.map((msg) => `<div class="bubble ${msg.role}">${escapeHtml(msg.content)}</div>`).join("");
    el.conversation.scrollTop = el.conversation.scrollHeight;
}

function renderChatQuestion() {
    if (state.phase !== "chat" || !state.currentQuestion) {
        el.chatResponseForm.innerHTML = "";
        el.chatCounter.textContent = `Question ${state.chatAnswered} of ${state.chatTotal || 0}`;
        return;
    }
    const q = state.currentQuestion;
    const idx = Math.min(state.chatAnswered + 1, state.chatTotal || state.chatAnswered + 1);
    el.chatCounter.textContent = `Question ${idx} of ${state.chatTotal || "?"}`;
    let inner = "";
    if (q.response_type === "free_text") {
        inner = `<label class="field"><span class="field-label">${escapeHtml(q.question_text || "Please share details")}</span><textarea id="chatText" rows="3"></textarea></label>`;
    } else if (q.response_type === "buttons") {
        inner = `<p class="field-label">${escapeHtml(q.question_text || "Choose one option")}</p>
            <input id="selectedValue" type="hidden">
            <div class="segmented-grid">${(q.options || []).map((opt) => `<button class="seg-btn" type="button" data-val="${escapeHtml(opt.value)}">${escapeHtml(opt.label)}</button>`).join("")}</div>
            <div id="chatSubWrap"></div>`;
    } else if (q.response_type === "checkboxes") {
        inner = `<p class="field-label">${escapeHtml(q.question_text || "Select all that apply")}</p>
            <div class="checkbox-grid">${(q.options || []).map((opt) => `<label><input type="checkbox" name="chat_checks" value="${escapeHtml(opt.value)}">${escapeHtml(opt.label)}</label>`).join("")}</div>`;
    }
    el.chatResponseForm.innerHTML = `${inner}<p class="helper">If unsure, answer your best estimate and continue.</p><button class="btn btn-primary" type="submit">Send</button>`;
    bindButtonChoices();
}

function bindButtonChoices() {
    const buttons = [...el.chatResponseForm.querySelectorAll("[data-val]")];
    const hidden = document.getElementById("selectedValue");
    if (!buttons.length || !hidden) return;
    buttons.forEach((btn) => btn.addEventListener("click", () => {
        buttons.forEach((node) => node.classList.remove("active"));
        btn.classList.add("active");
        hidden.value = btn.getAttribute("data-val");
        const sub = (state.currentQuestion.sub_fields || []).find((sf) => sf.show_if?.value === hidden.value);
        document.getElementById("chatSubWrap").innerHTML = sub
            ? `<label class="field"><span class="field-label">${escapeHtml(sub.label || "Additional detail")}</span><input id="chatSubInput" type="text"></label>`
            : "";
    }));
}

function renderFacts() {
    el.factsList.innerHTML = Object.entries(FACT_LABELS).map(([key, label]) => {
        const value = state.formData[key] ? String(state.formData[key]).replaceAll("_", " ") : "--";
        return `<div class="fact-row"><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`;
    }).join("");
}

function renderDocs() {
    if (!state.docs.length) {
        el.docList.innerHTML = `<span class="chip">No documents uploaded yet</span>`;
        return;
    }
    el.docList.innerHTML = state.docs.map((doc) => `<span class="chip good">${escapeHtml(doc.original_filename)}</span><span class="chip">${escapeHtml(doc.doc_type_guess || "other")}</span>`).join("");
}

function renderFinish() {
    if (state.phase !== "finished" || !state.finishData) return;
    const bucket = state.finishData.score_bucket || "unknown";
    const escalation = (state.finishData.escalation_flags || []).length
        ? state.finishData.escalation_flags.map((item) => `<span class="chip warn">${escapeHtml(item.category || item.trigger_id || "flag")}</span>`).join("")
        : `<span class="chip">No escalation triggers</span>`;
    const link = state.finishData.scheduling_link
        ? `<a class="btn btn-primary" href="${escapeHtml(state.finishData.scheduling_link)}" target="_blank" rel="noreferrer">Schedule Consultation</a>`
        : "";
    el.finishSummary.innerHTML = `
        <div class="finish-grid">
            <div class="metric"><p class="label">Case Type</p><p class="value">${escapeHtml((state.formData.case_type || "").replaceAll("_", " "))}</p></div>
            <div class="metric"><p class="label">Score</p><p class="value mono">${escapeHtml(String(state.finishData.score_total || 0))}/100</p></div>
            <div class="metric"><p class="label">Bucket</p><p class="value"><span class="bucket ${escapeHtml(bucket)}">${escapeHtml(bucket)}</span></p></div>
            <div class="metric"><p class="label">Recommended Action</p><p class="value">${escapeHtml(state.finishData.recommended_next_action || "-")}</p></div>
        </div>
        <p class="helper">${escapeHtml(bucketText(bucket))}</p>
        <div class="chip-list">${escalation}</div>
        <div style="margin-top: 12px; display: flex; gap: 10px; flex-wrap: wrap;">${link}<a class="btn btn-subtle" href="/dashboard">Open Dashboard</a></div>`;
}

function activeMilestone() {
    if (state.phase === "prestart") return 0;
    if (state.phase === "form") return detectStepMilestone(state.currentStep);
    if (state.phase === "chat") return 5;
    if (state.phase === "post") return 6;
    if (state.phase === "finished") return 6;
    return 0;
}

function detectStepMilestone(step) {
    if (!step) return 0;
    const keys = (step.fields || []).map((f) => f.key);
    if (keys.includes("case_type")) return 0;
    if (keys.includes("contact_email") || keys.includes("contact_phone")) return 4;
    if (keys.includes("injury_status") || keys.includes("treatment_type")) return 2;
    if (keys.some((k) => k.includes("insurance") || k.includes("insurer") || k.includes("claim"))) return 3;
    return 1;
}

function humanOptionLabel(question, value) {
    return (question.options || []).find((opt) => opt.value === value)?.label || value;
}

function addMessage(role, content) {
    state.messages.push({ role, content });
}

function bucketText(bucket) {
    if (bucket === "qualified") return "Strong signals. Prioritize attorney review.";
    if (bucket === "borderline") return "Potential fit with missing detail.";
    if (bucket === "reject") return "Lower fit with current information.";
    return "Intake stored.";
}

async function requestJSON(url, options) {
    const response = await fetch(url, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
    return data;
}

function banner(text, error = false, sticky = false) {
    el.statusBanner.classList.remove("hidden");
    el.statusBanner.classList.toggle("error", error);
    el.statusBanner.textContent = text;
    if (!sticky) {
        window.clearTimeout(banner.tid);
        banner.tid = window.setTimeout(() => el.statusBanner.classList.add("hidden"), 2400);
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
