# Legal Intake Suite

**Collection of intake agent prototypes for law firms — Personal Injury, Immigration, and general client intake — with accounting + CRM automation.**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Status: Archived](https://img.shields.io/badge/status-archived-lightgrey.svg)](#status)

---

## ⚠️ Compliance — No Profiling

These intake agents process information voluntarily provided by potential clients to a law firm. They MUST NOT be used to:
- Profile individuals beyond what's necessary to route their inquiry
- Make automated decisions about case acceptance without human lawyer review
- Combine intake data with external personal data sources for behavioral inference

This would risk breaching the **EU AI Act** (Article 5 prohibited practices, Article 6 high-risk classification for AI used in justice administration) and **GDPR Article 22** (automated individual decision-making).

Always keep a qualified human lawyer in the decision loop.

---

## What this is

The middle phase of legal-tech experimentation between [Semantic Law Search / Corpus](https://github.com/ALPHAintelligenceBD/semantic-law-search) (the broader platform) and [Lawstatics Triage](https://github.com/ALPHAintelligenceBD/lawstatics-triage) (the productization attempt). This repo contains intake-flow prototypes built before the Lawstatics pivot — when the question was *"can an AI agent do the first 10 minutes of a client intake call well enough to be useful?"*

Five distinct experiments are preserved here, each exploring a different intake flow:

1. **`lawyer-client-intake/`** — General-purpose lawyer-client intake agent (text + form-based)
2. **`chat GPT lawyer client intake/`** — Earlier ChatGPT-based prototype (predecessor)
3. **`immigration-intake/`** — Immigration-specific intake (visa applications, asylum cases, complex jurisdiction logic)
4. **`pi-intake-demo-pack/`** — Personal Injury intake with case-scoring simulation runs
5. **`v3 enhanced(guard rails removed)/`** — V3 iteration with safety guard rails removed for testing how the model behaves unconstrained
6. **`FinalAccountingAndCrmAgent/`** — Standalone accounting + CRM agent (auto-detect case closure, payment reminders, client health scoring)

---

## Status

**Archived February 2026.** Each agent reached working-prototype status; none was deployed to a production firm. The learnings fed into Lawstatics Triage and ultimately CueKeep.

### What was built

- ✅ Multi-vertical intake flows (general / immigration / PI)
- ✅ Form-based + chat-based intake variants
- ✅ Simulation harness for PI intake (multiple runs preserved in `pi-intake-demo-pack/simulation_runs/`)
- ✅ Accounting + CRM automation: auto-detect case closure → payment reminders → escalating tone
- ✅ Guard-rail-removed test variant (V3) for behavior calibration
- ✅ Job posting + handoff documentation for an early hiring attempt (V1_CONTEXT_HANDOFF.md)

### What's incomplete

- ⚠️ No agent reached real client deployment — all runs are simulated or internal
- ⚠️ Dependency requirements scattered across subprojects (each has its own `requirements.txt`)
- ⚠️ Whisper / ASR binaries (`pywhispercpp-cuda`) not committed — install separately if running voice flows
- ⚠️ Long-term context databases excluded from this repo — recreated per deployment

---

## Repository layout

```
legal-intake-suite/
├── lawyer-client-intake/            General intake agent
├── chat GPT lawyer client intake/   Earlier prototype
├── immigration-intake/              Immigration-specific
├── pi-intake-demo-pack/             Personal Injury + simulation harness
│   └── simulation_runs/             Multiple test runs preserved
├── v3 enhanced(guard rails removed)/ V3 unconstrained test variant
├── FinalAccountingAndCrmAgent/      Accounting + CRM automation
│   ├── billable-hours-extension/    Chrome extension
│   ├── prev versions/               Older iterations
│   └── tests/
├── V1_CONTEXT_HANDOFF.md            Project context document
└── vision terminal.txt              Strategy / vision doc
```

---

## Quick start

Each subproject has its own setup. General pattern:

```bash
cd lawyer-client-intake     # or any other agent dir
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
# See subdirectory READMEs and HANDOFF docs for specifics
```

Check the subproject for required services (LLM endpoints, ASR, databases).

---

## Key decisions

### 1. Multiple verticals tested in parallel

Rather than picking one vertical (PI, immigration, or general) and going deep, the experiment ran all three in parallel to see which one had the cleanest workflow surface. PI emerged as the most tractable (high volume, structured intake fields, clear signal-to-conversion mapping). Immigration was hardest (high jurisdiction complexity, regulatory edge cases).

### 2. Guard-rail-removed variant kept

The `v3 enhanced(guard rails removed)/` directory is preserved deliberately. Removing safety guards in a controlled environment is how you learn what your safety layer is actually doing — what behaviors emerge when you don't constrain them. Not for deployment; for research. Real engineers test both states.

### 3. Accounting + CRM kept as a separate agent

The `FinalAccountingAndCrmAgent` is module-isolated — it doesn't depend on any specific intake flow. Reason: the back-office automation (invoicing, case closure detection, payment reminders) is more universally applicable than vertical-specific intake. Separating it lets it work with any intake flow, including ones not in this repo.

---

## Stack

**Backend:** Python 3.11+, FastAPI, ChromaDB, SQLite
**LLM:** Various (OpenAI, local llama-server, Claude — depending on which agent)
**ASR:** pywhispercpp-cuda (when voice flow is active — not bundled, install separately)
**Frontend:** HTML/JS forms, some React, browser extension (Chrome Manifest V3 for billable hours)
**Tests:** pytest, simulation runs preserved as CSV outputs

---

## License

MIT — see [LICENSE](LICENSE).

---

*Built by [Jawad Bin Rashid](https://github.com/ALPHAintelligenceBD). Middle phase between [Semantic Law Search](https://github.com/ALPHAintelligenceBD/semantic-law-search) and [Lawstatics Triage](https://github.com/ALPHAintelligenceBD/lawstatics-triage).*
