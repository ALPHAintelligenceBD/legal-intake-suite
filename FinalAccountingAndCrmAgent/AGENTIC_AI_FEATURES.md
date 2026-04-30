# Agentic AI Features for Law Practice Management

> **Purpose**: Logic flow documentation for Accounting & CRM automation  
> **Target**: New York Solo Lawyers  
> **Version**: 2.0 (Post-Decision)

---

## Chosen Implementation Approaches

| Feature Area | Decision |
|--------------|----------|
| Client Data Entry | Manual form with enhanced fields (notes, referral source, client type, preferred contact, alternate contact) |
| Invoice Generation Trigger | Auto-prompt when case is marked closed |
| Payment Reminders | Auto-draft + lawyer approval before sending |
| Communication Drafting | Proactive suggestions with pre-drafted emails |
| Unbilled Work Detection | Check during invoice generation (scope-specific to that invoice's date range) |
| Client Health Monitoring | Dashboard display + threshold alerts with embedded draft emails |
| Voice Commands | Full agentic capability (all accounting + CRM actions) |
| Document Generation | Full suite (engagement, closing, fee agreements, receipts, status updates) |

---

# ACCOUNTING ROUTER FEATURES

## 1. Invoice Generation on Case Closure

### Trigger
Case status changes to "closed" in BHR system.

### Logic Flow
```
TRIGGER: Case status → "closed"
         │
         ▼
    Does invoice exist for this case_id?
         │
    ┌────┴────┐
    YES       NO
    │         │
    ▼         ▼
  (nothing)  Calculate unbilled hours from BHR
             │
             ▼
         Get client info from case record
             │
             ▼
         Get lawyer's hourly rate
             │
             ▼
         Create NOTIFICATION:
         - Type: UNBILLED_CASE_CLOSED
         - Contains: case_title, client_name, unbilled_hours, suggested_amount
         - Actions: [Generate Invoice] [Mark Non-Billable] [Dismiss]
```

### Questions for Logic Validation
1. What if the case has no billable hours recorded in BHR?
2. What if the case is re-opened after this notification fires?
3. Should we check for BOTH invoices AND pending invoice approvals?

---

## 2. Payment Reminder Auto-Draft

### Trigger
Scheduler runs every 3 hours (existing pattern).

### Logic Flow
```
SCHEDULER: check_payment_reminders()
         │
         ▼
    Get all invoices WHERE:
    - payment_status IN ('unpaid', 'partial')
    - due_date < today
    - user_id = current_user
         │
         ▼
    For each overdue invoice:
         │
         ▼
    Has reminder been sent in last 7 days?
    (Check reminder_log for this invoice)
         │
    ┌────┴────┐
    YES       NO
    │         │
    ▼         ▼
  (skip)   Calculate days_overdue
             │
             ▼
         Generate reminder email via LLM:
         - Tone based on days_overdue:
           - 1-7 days: friendly
           - 8-14 days: firm
           - 15-30 days: urgent
           - 30+ days: formal demand letter
             │
             ▼
         Create PENDING_APPROVAL:
         - action_type: EMAIL_SEND
         - Contains: full email draft, recipient, invoice_id
             │
             ▼
         Create NOTIFICATION:
         - Type: REMINDER_DRAFT_READY
         - Contains: invoice summary, client name, email preview
         - Actions: [Approve & Send] [Edit] [Dismiss]
```

### Questions for Logic Validation
1. What happens if lawyer never approves? Should we escalate or re-queue?
2. If client makes partial payment while approval is pending, should we auto-cancel the reminder?
3. Should the 7-day cooldown apply per-escalation-level or globally?

---

## 3. Scope-Aware Unbilled Work Detection

### Trigger
When generating an invoice (during invoice creation flow).

### Logic Flow
```
TRIGGER: User initiates invoice generation for case_id
         │
         ▼
    User selects/enters billing period:
    - period_start (date)
    - period_end (date)
         │
         ▼
    User enters line items (descriptions, hours, amounts)
         │
         ▼
    BEFORE creating pending approval:
         │
         ▼
    Query BHR for all activity WHERE:
    - case_id = selected case
    - activity_date BETWEEN period_start AND period_end
         │
         ▼
    Sum total BHR hours in this period
         │
         ▼
    Sum total hours from entered line items
    (Only HOURLY type line items)
         │
         ▼
    Calculate difference = BHR_hours - LineItem_hours
         │
    ┌────┴────┐
    diff > 0.5hr    diff ≤ 0.5hr
    │               │
    ▼               ▼
  Show WARNING:   (proceed normally)
  "X.X hours tracked but not
   included in this invoice"
    │
    ▼
  Actions: [Add Missing Hours] [Proceed Anyway] [Cancel]
```

### Questions for Logic Validation
1. What if the invoice has FIXED billing type items instead of HOURLY?
2. BHR tracks activity by session - what timestamp do we use? Start time? End time?
3. What if some BHR hours were already billed in a previous invoice for the same case?
4. Should we track which BHR sessions have been "claimed" by which invoice?

---

## 4. Billing Narrative Enhancement

### Trigger
During invoice generation, when line item descriptions are auto-generated from BHR data.

### Logic Flow
```
TRIGGER: Auto-generate line items from BHR
         │
         ▼
    Retrieve BHR activity summaries for the period
    (These contain: session timestamps, tab titles, existing narratives)
         │
         ▼
    For each logical work block (grouped by date + activity type):
         │
         ▼
    Send to LLM with prompt:
    - "Transform this activity data into professional billing narrative"
    - "Ensure NY-compliant non-block billing (specific task descriptions)"
    - "Do not invent details not present in the data"
         │
         ▼
    LLM returns polished narrative
         │
         ▼
    Create line item with:
    - description: LLM narrative
    - hours: from BHR
    - service_date: from BHR
```

### Questions for Logic Validation
1. What if LLM generates text that's factually incorrect? How does lawyer review?
2. Should we store the original BHR narrative alongside the enhanced version?
3. Rate limiting: if generating 20 line items, do we batch LLM calls?

---

## 5. Voice Commands - Accounting Operations

### Trigger
User activates voice input (microphone button).

### Logic Flow
```
TRIGGER: Voice input received
         │
         ▼
    Transcribe via Whisper ASR
         │
         ▼
    Parse intent via LLM:
    - Extract: intent_type, entities (case, client, amount, etc.)
         │
         ▼
    Route based on intent_type:
    
    ┌─────────────────────────────────────────────────────────────┐
    │ ACCOUNTING INTENTS                                          │
    ├─────────────────────────────────────────────────────────────┤
    │                                                              │
    │ "Invoice the Johnson case"                                   │
    │ → intent: generate_invoice                                   │
    │ → Find case by fuzzy name match                              │
    │ → Get unbilled hours                                         │
    │ → Create pending approval                                    │
    │ → Response: "Invoice drafted for $X. Approve?"               │
    │                                                              │
    │ "What's the status of invoice 42?"                           │
    │ → intent: query_invoice                                      │
    │ → Lookup invoice by number                                   │
    │ → Response: "Invoice 42 for $X is [paid/overdue by Y days]"  │
    │                                                              │
    │ "Send a reminder for the overdue Smith invoice"              │
    │ → intent: send_reminder                                      │
    │ → Find client by name, find their overdue invoice            │
    │ → Generate reminder draft                                    │
    │ → Create pending approval                                    │
    │ → Response: "Reminder drafted. Approve?"                     │
    │                                                              │
    │ "Mark invoice 38 as paid"                                    │
    │ → intent: mark_paid                                          │
    │ → Lookup invoice                                             │
    │ → Create pending approval (for payment recording)            │
    │ → Response: "Recording $X payment for invoice 38. Confirm?"  │
    │                                                              │
    │ "Add 2 hours to the Thompson case for research"              │
    │ → intent: add_hours                                          │
    │ → Find case                                                  │
    │ → Create BHR activity entry                                  │
    │ → Response: "Added 2 hours of research to Thompson case"     │
    │                                                              │
    │ "What's my revenue this month?"                              │
    │ → intent: query_analytics                                    │
    │ → Query invoices for current month                           │
    │ → Calculate totals                                           │
    │ → Response: "This month: $X billed, $Y collected"            │
    └─────────────────────────────────────────────────────────────┘
```

### Questions for Logic Validation
1. Fuzzy matching: what if "Johnson" matches multiple cases/clients?
2. Should ALL write operations require pending approval, or only financial ones?
3. What if ASR transcription is poor quality? Confidence threshold?
4. Should we store voice command history for audit?

---

## 6. Document Generation - Accounting Documents

### Types
- **Invoice/Receipt**: Already exists in `receipt_generator.py`
- **Payment Receipt**: Generated when payment is recorded
- **Final Billing Statement**: Generated on case closure

### Logic Flow for Payment Receipt
```
TRIGGER: Payment recorded for invoice
         │
         ▼
    Fetch invoice details
         │
         ▼
    Fetch client details
         │
         ▼
    Calculate:
    - Amount paid (this payment)
    - Previous payments
    - Remaining balance
         │
         ▼
    Generate receipt from template:
    - Include: payment date, amount, invoice reference
    - Include: payment method if recorded
    - Include: remaining balance if partial
         │
         ▼
    Return: {document_text, pdf_url?}
    (PDF generation is optional future enhancement)
```

---

# CRM ROUTER FEATURES

## 7. Proactive Communication Drafting

### Trigger
Scheduler runs daily (e.g., 9 AM).

### Logic Flow
```
SCHEDULER: check_communication_suggestions()
         │
         ▼
    Get all active clients for user
         │
         ▼
    For each client:
         │
         ▼
    Get last contact from contact_history table
         │
         ▼
    Calculate days_since_last_contact
         │
         ▼
    ┌─────────────────────────────────────┐
    │ If days_since_last_contact > 30:   │
    └─────────────────────────────────────┘
         │
         ▼
    Get last contact details:
    - subject
    - notes
    - any open matters for this client
         │
         ▼
    Generate check-in email via LLM:
    - Context: lawyer name, client name, days since contact
    - Context: last contact subject
    - Instruction: brief, warm, professional
         │
         ▼
    Create NOTIFICATION:
    - Type: COMMUNICATION_SUGGESTION
    - Contains: client info, reason, FULL DRAFT EMAIL (subject + body)
    - Actions: [Send] [Edit & Send] [Snooze 7 days] [Dismiss]
```

### Questions for Logic Validation
1. What if client has multiple open matters - should draft mention any of them?
2. Should we track "snoozed" clients to avoid re-suggesting too soon?
3. What's the upper bound - should we suggest for clients not contacted in 365 days?
4. Should inactive/closed clients be excluded?

---

## 8. Client Health Monitoring

### Trigger
Scheduler runs daily.

### Logic Flow
```
SCHEDULER: calculate_client_health_scores()
         │
         ▼
    For each client:
         │
         ├─── Factor 1: Days since last contact (30% weight)
         │    - 0-7 days: 100 points
         │    - 8-14 days: 80 points
         │    - 15-30 days: 60 points
         │    - 31-60 days: 40 points
         │    - 60+ days: 20 points
         │
         ├─── Factor 2: Payment promptness (25% weight)
         │    - Average days to pay vs payment_terms
         │    - Pays early/on-time: 100 points
         │    - Pays 1-7 days late: 80 points
         │    - Pays 8-14 days late: 60 points
         │    - Pays 15+ days late: 40 points
         │    - Has outstanding overdue: 20 points
         │
         ├─── Factor 3: Outstanding balance (15% weight)
         │    - No outstanding: 100 points
         │    - Outstanding < $500: 80 points
         │    - Outstanding $500-$2000: 60 points
         │    - Outstanding > $2000: 40 points
         │
         └─── Factor 4: Engagement (30% weight)
              - Has active matters: +50 points
              - Responded to last communication: +25 points
              - Has pending follow-ups completed: +25 points
         │
         ▼
    Calculate weighted score (0-100)
         │
         ▼
    Store in client_health_scores table:
    - health_score
    - calculated_at
    - individual factor values
         │
         ▼
    If health_score < 50:
         │
         ▼
    Generate health alert notification:
    - Include: concerns list
    - Include: DRAFT check-in email
    - Actions: [Send Check-In] [Schedule Call] [View Details] [Dismiss]
```

### Questions for Logic Validation
1. Should health score be visible to clients? (Probably not)
2. If client has no invoices yet, how do we score payment promptness?
3. New clients with no history - should they start at 100 or neutral 70?
4. Should alerts be throttled (once per week per client)?

---

## 9. Document Generation - CRM Documents

### Types
- **Engagement Letter**: Generated for new client onboarding
- **Fee Agreement**: Accompanies engagement letter
- **Closing Letter**: Generated when case closes
- **Status Update Letter**: On-demand or scheduled

### Logic Flow for Engagement Letter
```
TRIGGER: User clicks "Generate Engagement Letter" for client
         │
         ▼
    Collect required information:
    - Matter description
    - Fee arrangement type (hourly/flat/contingency)
    - Hourly rate OR flat fee amount
    - Retainer amount (if applicable)
         │
         ▼
    Fetch client details:
    - Name, address, email
         │
         ▼
    Fetch lawyer/firm details from profile
         │
         ▼
    Select appropriate template based on:
    - Fee arrangement type
    - Matter type (if templates differ)
         │
         ▼
    Populate template with:
    - Date
    - Client info
    - Matter description
    - Fee terms
    - NY-required disclosures (Part 1215)
         │
         ▼
    Return document for preview
         │
         ▼
    User can: [Download PDF] [Edit] [Send to Client]
```

### Logic Flow for Closing Letter
```
TRIGGER: Case marked as closed
         │
         ▼
    Fetch case details:
    - case_title
    - client_id
    - outcome summary (if recorded)
         │
         ▼
    Fetch billing status:
    - Total billed
    - Total paid
    - Outstanding balance
         │
         ▼
    Compile document return list:
    - (Future: track documents per case)
    - For now: generic "original documents" statement
         │
         ▼
    Generate closing letter from template
         │
         ▼
    Create NOTIFICATION:
    - Type: CASE_CLOSED_LETTER_READY
    - Contains: letter preview
    - Actions: [Download] [Send to Client] [Skip]
```

### Questions for Logic Validation
1. Should engagement letter auto-populate a retainer record if retainer amount > 0?
2. Should sending engagement letter auto-create a contact_history entry?
3. What if closing letter is generated but case is later re-opened?

---

## 10. Voice Commands - CRM Operations

### Logic Flow
```
    ┌─────────────────────────────────────────────────────────────┐
    │ CRM INTENTS                                                  │
    ├─────────────────────────────────────────────────────────────┤
    │                                                              │
    │ "Add a new client named Sarah Mitchell"                      │
    │ → intent: create_client                                      │
    │ → Create pending approval with client_name = "Sarah Mitchell"│
    │ → Response: "Creating client Sarah Mitchell. Add details?"   │
    │                                                              │
    │ "Schedule a follow-up with Johnson for next Tuesday"         │
    │ → intent: schedule_followup                                  │
    │ → Find client by name                                        │
    │ → Create contact_history entry with follow_up_date           │
    │ → Response: "Follow-up scheduled with Johnson for [date]"    │
    │                                                              │
    │ "When did I last contact the Smith client?"                  │
    │ → intent: query_contact_history                              │
    │ → Find client, query contact_history                         │
    │ → Response: "Last contact with Smith: [date] - [subject]"    │
    │                                                              │
    │ "Draft an email to Martinez about case status"               │
    │ → intent: draft_email                                        │
    │ → Find client, get their active cases                        │
    │ → Generate draft via LLM                                     │
    │ → Create notification with draft                             │
    │ → Response: "Email drafted. Review in notifications."        │
    │                                                              │
    │ "What clients haven't I contacted this month?"               │
    │ → intent: query_engagement                                   │
    │ → Query clients with no contact_history in last 30 days      │
    │ → Response: "3 clients: [names]. Want to send check-ins?"    │
    │                                                              │
    │ "Generate engagement letter for the new Wilson client"       │
    │ → intent: generate_document                                  │
    │ → Find client                                                │
    │ → Prompt for missing info (fee arrangement, etc.)            │
    │ → Or create notification to complete in UI                   │
    └─────────────────────────────────────────────────────────────┘
```

---

# SHARED INFRASTRUCTURE

## 11. Automated Email System

> **Scope**: This is the unified outbound email system used by BOTH Accounting and CRM routers.
> Any feature requiring automated email to clients flows through this system.

### Email Categories

| Category | Examples | Trigger Type |
|----------|----------|--------------|
| **Relationship** | Birthday wishes, holiday greetings, anniversary notes | Scheduled (date-based) |
| **Transactional** | Payment reminders, invoice delivery, receipt confirmation | Event-based |
| **Case Updates** | Status updates, milestone notifications, deadline reminders | Event or scheduled |
| **Follow-ups** | Check-in emails, meeting reminders, document requests | System-suggested |

---

### 11a. Relationship Emails (Birthdays, Holidays)

#### Trigger
Scheduler runs daily at 8 AM.

#### Data Required
- Client record must have `date_of_birth` field (NEW field to add to clients table)
- System maintains holiday calendar with configurable dates

#### Logic Flow
```
SCHEDULER: check_relationship_emails()
         │
         ▼
    Get today's date
         │
         ▼
    ┌─── BIRTHDAY CHECK ───┐
    │                       │
    │  Query clients WHERE: │
    │  - MONTH(date_of_birth) = MONTH(today)
    │  - DAY(date_of_birth) = DAY(today)
    │  - user_id = current_user
    │         │
    │         ▼
    │  For each matching client:
    │         │
    │         ▼
    │  Has birthday email been sent this year?
    │  (Check email_log for client_id + type + year)
    │         │
    │    ┌────┴────┐
    │    YES       NO
    │    │         │
    │    ▼         ▼
    │  (skip)   Generate birthday email:
    │           - "Happy Birthday, {client_name}!"
    │           - Professional but warm tone
    │           - Brief (2-3 sentences)
    │                 │
    │                 ▼
    │           Queue for sending or approval (configurable)
    └───────────────────┘
         │
         ▼
    ┌─── HOLIDAY CHECK ───┐
    │                      │
    │  Query holiday_calendar WHERE:
    │  - date = today OR date = today + X days (advance notice)
    │         │
    │         ▼
    │  For matching holiday:
    │         │
    │         ▼
    │  Get all active clients
    │         │
    │         ▼
    │  Has holiday email been sent this year for this holiday?
    │         │
    │    ┌────┴────┐
    │    YES       NO
    │    │         │
    │    ▼         ▼
    │  (skip)   Generate holiday email:
    │           - Holiday-specific greeting
    │           - Sign off from lawyer
    │                 │
    │                 ▼
    │           Queue for BATCH sending (one approval for all)
    └──────────────────┘
```

#### Holiday Calendar Structure
```
holiday_calendar table:
- id
- holiday_name (e.g., "Christmas", "New Year", "Thanksgiving")
- month
- day
- send_days_before (0 = day of, 1 = day before, etc.)
- email_template_key
- enabled (boolean)
- created_by (user_id, for custom holidays)
```

#### Questions for Logic Validation
1. Should birthday/holiday emails require approval, or auto-send?
2. What if client has opted out of marketing emails? Need consent tracking?
3. Should lawyer be able to preview batch holiday emails before sending?
4. Time zone handling - whose 8 AM (server? client? lawyer?)?

---

### 11b. Transactional Emails (Reminders, Receipts)

These flow through the Automated Email System from their respective features:

#### Sources
| Source Feature | Email Type | See Section |
|----------------|------------|-------------|
| Payment Reminder Auto-Draft (Accounting #2) | Payment reminder | Section 2 |
| Payment Recording | Receipt confirmation | Section 6 |
| Invoice Generation | Invoice delivery | On creation |
| Thank You Email | Post-payment thank you | Existing email_templates.py |

#### Logic Flow for Unified Sending
```
ANY FEATURE:
    Calls → email_queue.add(email_data)
         │
         ▼
    email_queue table:
    - queue_id
    - user_id
    - client_id
    - email_type (reminder, receipt, invoice, etc.)
    - subject
    - body
    - to_email
    - status: pending | approved | sent | failed
    - requires_approval: boolean
    - created_at
    - approved_at
    - sent_at
         │
         ▼
    If requires_approval = true:
         │
         ▼
    Create pending_approval linking to queue_id
         │
         ▼
    On approval:
         │
         ▼
    email_sender.send(email_data)
         │
         ├── SUCCESS: Update status = 'sent', record sent_at
         │
         └── FAILURE: Update status = 'failed', log error, notify lawyer
```

#### Questions for Logic Validation
1. Should failed emails auto-retry? How many times? What interval?
2. What if client email bounces (invalid address)?
3. Should we track email open/click rates? (Privacy implications)

---

### 11c. Case Update Emails

#### Trigger
- Case status changes
- Case milestone reached
- Court date approaching
- Document filed/received

#### Logic Flow
```
TRIGGER: Case event occurs (status change, milestone, etc.)
         │
         ▼
    Determine update type:
    - STATUS_CHANGE: "Your case status has been updated to [X]"
    - MILESTONE: "Important milestone reached: [X]"
    - DEADLINE: "Upcoming deadline: [X] in [N] days"
    - DOCUMENT: "New document [X] has been filed/received"
         │
         ▼
    Get client(s) associated with case
         │
         ▼
    Check client communication preferences:
    - preferred_contact_method
    - notification_frequency (immediate, daily_digest, weekly_digest)
         │
         ▼
    ┌─────────────────────────────────────────────────────────┐
    │ If notification_frequency = 'immediate':               │
    │     → Generate email immediately                       │
    │     → Queue for sending/approval                       │
    │                                                         │
    │ If notification_frequency = 'daily_digest':            │
    │     → Store in digest_queue                            │
    │     → Daily job batches and sends one email            │
    │                                                         │
    │ If notification_frequency = 'weekly_digest':           │
    │     → Store in digest_queue                            │
    │     → Weekly job batches and sends one email           │
    └─────────────────────────────────────────────────────────┘
         │
         ▼
    Generate email content via template or LLM:
    - Include: case title, update summary
    - Exclude: privileged/confidential details
    - Professional tone
         │
         ▼
    Queue for sending
```

#### Questions for Logic Validation
1. What case details are safe to include in email (unencrypted)?
2. Should digest emails be per-case or combined across all client's cases?
3. Who decides notification_frequency - lawyer or client?
4. What if email contains case-sensitive information - encryption?

---

### 11d. Email Sending Infrastructure

#### Current State
System generates `mailto:` links for manual sending.

#### Target State
Add optional SMTP sending with lawyer approval toggle.

#### Configuration Required
```
email_config table:
- user_id
- smtp_enabled: boolean
- smtp_host: string
- smtp_port: integer
- smtp_username: string
- smtp_password: encrypted
- smtp_from_email: string
- smtp_from_name: string
- require_approval_for: JSON array of email_types
- auto_send_enabled_for: JSON array of email_types
```

#### Logic Flow
```
email_sender.send(email_data):
         │
         ▼
    Get email_config for user
         │
         ▼
    ┌────────┐
    │smtp_enabled?│
    └────┬───┘
    ┌────┴────┐
    YES       NO
    │         │
    ▼         ▼
  SMTP      Return mailto: link
  Send      (current behavior)
    │
    ▼
  Attempt SMTP send:
  - Connect to server
  - Authenticate
  - Send email
  - Handle response
    │
    ├── SUCCESS: log, update queue, return confirmation
    │
    └── FAILURE: log error, mark failed, return error for retry/notification
```

#### Approval Modes
```
email_config.require_approval_for could contain:
- "payment_reminder" → requires approval
- "receipt" → auto-send (no approval needed)
- "birthday" → requires approval
- "case_update" → auto-send
- "holiday" → batch approval

Lawyer configures this per email type.
```

#### Questions for Logic Validation
1. How do we securely store SMTP credentials?
2. What if SMTP server is down? Retry queue logic?
3. Should there be rate limiting to prevent spam flags?
4. How do we handle unsubscribe requests?
5. GDPR/privacy: should we log email content or just metadata?

---

### New Data Tables Required

```sql
-- Client birthday and preferences
ALTER TABLE clients ADD COLUMN date_of_birth TEXT;
ALTER TABLE clients ADD COLUMN email_opt_out INTEGER DEFAULT 0;
ALTER TABLE clients ADD COLUMN notification_frequency TEXT DEFAULT 'immediate';

-- Holiday calendar
CREATE TABLE holiday_calendar (
    id TEXT PRIMARY KEY,
    holiday_name TEXT NOT NULL,
    month INTEGER NOT NULL,
    day INTEGER NOT NULL,
    send_days_before INTEGER DEFAULT 0,
    email_template_key TEXT,
    enabled INTEGER DEFAULT 1,
    created_by INTEGER,  -- NULL = system default
    UNIQUE(month, day, created_by)
);

-- Email queue for unified sending
CREATE TABLE email_queue (
    queue_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    client_id TEXT,
    email_type TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    to_email TEXT NOT NULL,
    cc_email TEXT,
    status TEXT DEFAULT 'pending',  -- pending, approved, sent, failed
    requires_approval INTEGER DEFAULT 1,
    approval_id TEXT,  -- links to pending_approvals
    error_message TEXT,
    retry_count INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    approved_at TEXT,
    sent_at TEXT,
    FOREIGN KEY (client_id) REFERENCES clients(client_id),
    FOREIGN KEY (approval_id) REFERENCES pending_approvals(approval_id)
);

-- Email sending configuration per user
CREATE TABLE email_config (
    user_id INTEGER PRIMARY KEY,
    smtp_enabled INTEGER DEFAULT 0,
    smtp_host TEXT,
    smtp_port INTEGER DEFAULT 587,
    smtp_username TEXT,
    smtp_password_encrypted TEXT,
    smtp_from_email TEXT,
    smtp_from_name TEXT,
    require_approval_for TEXT,  -- JSON array
    auto_send_enabled_for TEXT,  -- JSON array
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Email sending log (audit trail)
CREATE TABLE email_log (
    log_id TEXT PRIMARY KEY,
    queue_id TEXT,
    user_id INTEGER NOT NULL,
    client_id TEXT,
    email_type TEXT NOT NULL,
    to_email TEXT NOT NULL,
    subject TEXT NOT NULL,
    body_hash TEXT,  -- Hash instead of full body for privacy
    status TEXT NOT NULL,  -- sent, failed, bounced
    sent_at TEXT,
    error_message TEXT,
    FOREIGN KEY (queue_id) REFERENCES email_queue(queue_id)
);

-- Digest queue for batched notifications
CREATE TABLE digest_queue (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    client_id TEXT NOT NULL,
    digest_type TEXT NOT NULL,  -- daily, weekly
    event_type TEXT NOT NULL,
    event_summary TEXT NOT NULL,
    event_data TEXT,  -- JSON
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    processed INTEGER DEFAULT 0
);
```

---

## Cross-Cutting Concerns

### Pending Approval Pattern
All data-modifying operations flow through pending_approvals:
```
User Action or AI Suggestion
         │
         ▼
    Create pending_approval record:
    - action_type: CREATE | UPDATE | DELETE | EMAIL_SEND
    - target_table: clients | invoices | etc.
    - proposed_data: JSON of changes
    - status: pending
         │
         ▼
    Show in Approvals section (existing UI)
         │
         ▼
    User: [Approve] or [Reject]
         │
    ┌────┴────┐
  APPROVE    REJECT
    │          │
    ▼          ▼
  Execute   Delete record
  action    (nothing happens)
```

### Notification Pattern
All proactive suggestions use notifications:
```
AI Agent or Scheduler
         │
         ▼
    Create notification_log record:
    - notification_type: specific type
    - content: JSON with all data + embedded drafts
    - delivery_method: IN_APP
         │
         ▼
    Frontend polls for notifications
         │
         ▼
    Display in notification area with action buttons
```

### LLM Usage Points
| Feature | LLM Call | Prompt Type |
|---------|----------|-------------|
| Billing Narrative Enhancement | Generate professional description | Transformation |
| Payment Reminder Drafting | Generate email based on tone/urgency | Generation |
| Communication Suggestion | Generate check-in email | Generation |
| Voice Intent Parsing | Extract intent + entities | Classification |
| Document Status Update | Generate case status summary | Summarization |

---

## Data Dependencies

```
clients table
    │
    ├──► contact_history (1:many)
    ├──► client_health_scores (1:1)
    ├──► retainers (1:many)
    └──► invoices (via case linkage)

cases table (BHR)
    │
    ├──► invoices (1:many)
    ├──► billable_reports (1:many)
    └──► activity snapshots (1:many)

invoices table
    │
    ├──► invoice_line_items (1:many)
    ├──► payment_log (1:many)
    ├──► reminder_log (1:many)
    └──► retainer_invoice_links (many:many with retainers)

pending_approvals (central approval queue)
    │
    └──► notifications (linked for display)
```

---

*This document defines the logic flows for AI code implementation. Review for logical errors, edge cases, and race conditions.*
