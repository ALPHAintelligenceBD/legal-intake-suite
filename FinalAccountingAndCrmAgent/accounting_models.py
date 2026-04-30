"""
accounting_models.py - Pydantic Models for Accounting System
=============================================================
Data models for request/response validation in the BHR Receipt Agent.

Target Users: New York Solo Lawyers
NOTE: Extend jurisdiction here for other states/countries

Author: BHR Receipt Agent
Version: 1.0.0
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, EmailStr, field_validator
from enum import Enum


# =============================================================================
# ENUMS
# =============================================================================

class BillingType(str, Enum):
    """Billing type for invoice line items."""
    HOURLY = "HOURLY"
    FIXED = "FIXED"


class PaymentStatus(str, Enum):
    """Payment status for invoices."""
    UNPAID = "unpaid"
    PARTIAL = "partial"
    PAID = "paid"


class ApprovalStatus(str, Enum):
    """Status for pending approvals."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ActionType(str, Enum):
    """Action types for pending approvals."""
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"


class NotificationType(str, Enum):
    """Types of notifications."""
    REMINDER = "REMINDER"
    DAILY_SUMMARY = "DAILY_SUMMARY"
    WEEKLY_TREND = "WEEKLY_TREND"
    PAYMENT_RECEIVED = "PAYMENT_RECEIVED"
    INVOICE_CREATED = "INVOICE_CREATED"
    UNBILLED_WARNING = "UNBILLED_WARNING"


class DeliveryMethod(str, Enum):
    """Notification delivery methods."""
    IN_APP = "IN_APP"
    EMAIL = "EMAIL"
    BOTH = "BOTH"


class RetainerStatus(str, Enum):
    """Status for retainer agreements."""
    ACTIVE = "active"
    EXPIRED = "expired"
    DEPLETED = "depleted"
    NONE = "none"


class ContactType(str, Enum):
    """Types of client communications."""
    CALL = "call"
    EMAIL = "email"
    MEETING = "meeting"
    LETTER = "letter"
    OTHER = "other"


# =============================================================================
# CLIENT MODELS
# =============================================================================

class ClientCreate(BaseModel):
    """
    Request model for creating a new client.

    All fields are provided by the lawyer during client intake.
    """
    client_name: str = Field(..., min_length=1, description="Client display name")
    email: Optional[EmailStr] = Field(None, description="Client email address")
    phone: Optional[str] = Field(None, description="Client phone number")
    intake_date: Optional[str] = Field(None, description="Date of client intake (ISO format)")
    work_type: Optional[str] = Field(None, description="Type of work (e.g., Contract Review, Litigation)")
    payment_terms_days: int = Field(30, ge=1, description="Payment due in X days (default 30)")

    # Address fields (mailing address)
    street_address: Optional[str] = Field(None, description="Street address")
    city: Optional[str] = Field(None, description="City")
    state: Optional[str] = Field("NY", description="State (default NY)")
    zip_code: Optional[str] = Field(None, description="ZIP code")

    # Billing address (if different from mailing)
    use_separate_billing_address: bool = Field(False, description="Use separate billing address")
    billing_street_address: Optional[str] = Field(None, description="Billing street address")
    billing_city: Optional[str] = Field(None, description="Billing city")
    billing_state: Optional[str] = Field(None, description="Billing state")
    billing_zip_code: Optional[str] = Field(None, description="Billing ZIP code")


class ClientUpdate(BaseModel):
    """Request model for updating a client."""
    client_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    work_type: Optional[str] = None
    payment_terms_days: Optional[int] = Field(None, ge=1)

    # Address fields
    street_address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None

    # Billing address
    use_separate_billing_address: Optional[bool] = None
    billing_street_address: Optional[str] = None
    billing_city: Optional[str] = None
    billing_state: Optional[str] = None
    billing_zip_code: Optional[str] = None


class ClientResponse(BaseModel):
    """Response model for client data."""
    client_id: str
    user_id: int
    client_name: str
    email: Optional[str]
    phone: Optional[str]
    intake_date: Optional[str]
    work_type: Optional[str]
    payment_terms_days: int

    # Address fields
    street_address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None

    # Billing address
    use_separate_billing_address: bool = False
    billing_street_address: Optional[str] = None
    billing_city: Optional[str] = None
    billing_state: Optional[str] = None
    billing_zip_code: Optional[str] = None

    created_at: str
    updated_at: str


# =============================================================================
# INVOICE LINE ITEM MODELS
# =============================================================================

class LineItemCreate(BaseModel):
    """
    Request model for creating an invoice line item.

    Supports both HOURLY (hours * rate) and FIXED (fixed amount) billing.
    Each line item should be specific - no block billing per NY standards.
    """
    description: str = Field(..., min_length=1, description="Task description (specific, not block)")
    service_date: Optional[str] = Field(None, description="Date work was performed (ISO format)")
    billing_type: BillingType = Field(..., description="HOURLY or FIXED")

    # For HOURLY billing
    hours: Optional[float] = Field(None, ge=0, description="Hours worked (required if HOURLY)")
    hourly_rate: Optional[float] = Field(None, ge=0, description="Rate per hour (required if HOURLY)")

    # For FIXED billing
    fixed_amount: Optional[float] = Field(None, ge=0, description="Fixed amount (required if FIXED)")

    @field_validator('hours', 'hourly_rate', 'fixed_amount', mode='before')
    @classmethod
    def validate_billing_fields(cls, v):
        """Allow None values for optional billing fields."""
        return v

    def calculate_amount(self) -> float:
        """Calculate the line item amount based on billing type."""
        if self.billing_type == BillingType.HOURLY:
            if self.hours is not None and self.hourly_rate is not None:
                return round(self.hours * self.hourly_rate, 2)
            raise ValueError("HOURLY billing requires hours and hourly_rate")
        else:  # FIXED
            if self.fixed_amount is not None:
                return round(self.fixed_amount, 2)
            raise ValueError("FIXED billing requires fixed_amount")


class LineItemResponse(BaseModel):
    """Response model for invoice line item."""
    line_item_id: str
    invoice_id: str
    description: str
    service_date: Optional[str]
    billing_type: str
    hours: Optional[float]
    hourly_rate: Optional[float]
    fixed_amount: Optional[float]
    amount: float


# =============================================================================
# INVOICE MODELS
# =============================================================================

class InvoiceGenerateRequest(BaseModel):
    """
    Request model for generating an invoice.

    Requires case_id (even if case is empty in BHR system).
    Client is looked up from the case or specified directly.
    """
    case_id: str = Field(..., description="Case ID (required - even if case is empty)")
    case_name: Optional[str] = Field(None, description="Case name/title (if not in BHR system)")
    client_id: Optional[str] = Field(None, description="Client ID (if client exists in accounting DB)")

    # If creating invoice without existing client
    client_name: Optional[str] = Field(None, description="Client name (if no client_id)")
    client_email: Optional[str] = Field(None, description="Client email")
    client_phone: Optional[str] = Field(None, description="Client phone")

    # Billing details
    billing_type: BillingType = Field(BillingType.HOURLY, description="Default billing type")
    line_items: Optional[List[LineItemCreate]] = Field(None, description="Manual line items (optional)")

    # If not provided, auto-pull from billable_reports
    auto_pull_summary: bool = Field(True, description="Auto-pull work summary from billable_reports")

    # For FIXED billing type - flat fee amount
    fixed_amount: Optional[float] = Field(None, ge=0, description="Flat fee amount (required if billing_type=FIXED)")

    notes: Optional[str] = Field(None, description="Additional invoice notes")


class InvoiceUpdateRequest(BaseModel):
    """Request model for updating an invoice."""
    due_date: Optional[str] = None
    notes: Optional[str] = None
    # Line items updated separately through pending approvals


class InvoiceResponse(BaseModel):
    """Response model for invoice data."""
    invoice_id: str
    invoice_number: int
    client_id: Optional[str]
    client_name: Optional[str]
    case_id: str
    case_name: Optional[str]
    user_id: int
    invoice_date: str
    due_date: str
    billing_type: str
    subtotal: float
    tax_rate: float
    tax_amount: float
    total: float
    payment_status: str
    amount_paid: float
    work_summary: Optional[str]
    notes: Optional[str]
    line_items: List[LineItemResponse]
    created_at: str
    updated_at: str


class InvoiceListResponse(BaseModel):
    """Response model for listing invoices."""
    invoices: List[InvoiceResponse]
    total_count: int
    total_unpaid: float
    total_partial: float
    total_paid: float


# =============================================================================
# PAYMENT MODELS
# =============================================================================

class MarkPaidRequest(BaseModel):
    """
    Request model for marking an invoice as paid.

    This is a SEPARATE CLICK EVENT - critical for preventing lost revenue.
    NO LLM involved - direct DB operation.
    """
    confirm: bool = Field(..., description="Must be True to confirm payment")
    notes: Optional[str] = Field(None, description="Optional payment notes")


class PartialPaymentRequest(BaseModel):
    """
    Request model for recording a partial payment.

    Updates invoice to 'partial' status and tracks amount_paid.
    """
    amount: float = Field(..., gt=0, description="Amount being paid")
    confirm: bool = Field(..., description="Must be True to confirm payment")
    notes: Optional[str] = Field(None, description="Optional payment notes")

    @field_validator('amount')
    @classmethod
    def validate_positive_amount(cls, v):
        """Ensure amount is positive."""
        if v <= 0:
            raise ValueError("Amount must be positive")
        return round(v, 2)


class PaymentResponse(BaseModel):
    """Response model after payment operation."""
    invoice_id: str
    invoice_number: int
    previous_status: str
    new_status: str
    amount_paid: float
    total: float
    balance_due: float
    suggest_send_thanks: bool
    payment_log_id: str


# =============================================================================
# APPROVAL MODELS
# =============================================================================

class PendingApprovalResponse(BaseModel):
    """Response model for pending approval."""
    approval_id: str
    user_id: int
    action_type: str
    target_table: str
    target_id: Optional[str]
    proposed_data: Dict[str, Any]
    status: str
    created_at: str


class ApprovalActionRequest(BaseModel):
    """Request model for approving/rejecting a pending change."""
    confirm: bool = Field(..., description="Must be True to confirm action")


class ApprovalListResponse(BaseModel):
    """Response model for listing pending approvals."""
    approvals: List[PendingApprovalResponse]
    count: int


# =============================================================================
# NOTIFICATION MODELS
# =============================================================================

class NotificationResponse(BaseModel):
    """Response model for notification."""
    notification_id: str
    user_id: int
    notification_type: str
    content: str
    delivery_method: str
    email_text: Optional[str]
    delivered_at: str
    read_at: Optional[str]


class NotificationListResponse(BaseModel):
    """Response model for listing notifications."""
    notifications: List[NotificationResponse]
    unread_count: int
    total_count: int


# =============================================================================
# REMINDER MODELS
# =============================================================================

class ReminderGenerateRequest(BaseModel):
    """Request model for generating a reminder."""
    # No additional fields needed - uses invoice data


class ReminderResponse(BaseModel):
    """Response model for generated reminder."""
    reminder_id: str
    invoice_id: str
    invoice_number: int
    client_name: str
    client_email: Optional[str]
    due_date: str
    amount_due: float
    days_overdue: int
    email_text: str
    # CONNECTOR: Add SMS text here when SMS integration is added


class ThanksGenerateRequest(BaseModel):
    """Request model for generating a thank-you message."""
    # No additional fields needed - uses invoice data


class ThanksResponse(BaseModel):
    """Response model for generated thank-you message."""
    invoice_id: str
    invoice_number: int
    client_name: str
    client_email: Optional[str]
    amount_paid: float
    email_text: str
    # CONNECTOR: Add SMS text here when SMS integration is added


# =============================================================================
# ACCOUNTANT AI MODELS
# =============================================================================

class AccountantAskRequest(BaseModel):
    """
    Request model for asking the Accountant AI.

    The AI will respond with context from:
    - accounting.db (pending invoices, payments, etc.)
    - semantic_accounting_info_db (ChromaDB semantic search)
    """
    question: str = Field(..., min_length=1, description="Question to ask the accountant")


class AccountantAskResponse(BaseModel):
    """Response model from Accountant AI."""
    question: str
    answer: str
    context_used: Dict[str, Any]  # What data was used to generate the answer


# =============================================================================
# TREND ANALYSIS MODELS
# =============================================================================

class TrendAnalysisRequest(BaseModel):
    """Request model for trend analysis."""
    period_months: int = Field(12, ge=1, le=60, description="Number of months to analyze")


class MonthlyRevenue(BaseModel):
    """Monthly revenue data point."""
    month: str  # Format: YYYY-MM
    revenue: float
    invoice_count: int
    paid_count: int
    unpaid_count: int


class ClientRevenue(BaseModel):
    """Revenue breakdown by client."""
    client_id: str
    client_name: str
    total_revenue: float
    paid: float
    unpaid: float
    invoice_count: int


class TrendAnalysisResponse(BaseModel):
    """
    Response model for trend analysis.

    Returns both JSON data (for charts) and LLM narrative.
    """
    # JSON data for frontend charts
    monthly_revenue: List[MonthlyRevenue]
    revenue_by_client: List[ClientRevenue]
    total_revenue: float
    total_collected: float
    total_outstanding: float
    month_over_month_growth: Optional[float]  # Percentage

    # LLM-generated narrative
    narrative: str

    # Metadata
    period_start: str
    period_end: str
    generated_at: str


# =============================================================================
# SCHEDULER MODELS
# =============================================================================

class SchedulerJobStatus(BaseModel):
    """Status of a scheduled job."""
    job_name: str
    user_id: int
    last_run: Optional[str]
    next_run: str
    interval_hours: float
    enabled: bool


class SchedulerStatusResponse(BaseModel):
    """Response model for scheduler status."""
    jobs: List[SchedulerJobStatus]
    current_time: str


# =============================================================================
# TAX CONFIGURATION MODELS
# =============================================================================

class TaxConfigUpdate(BaseModel):
    """
    Request model for updating tax configuration.

    NOTE: If frontend tax config functionality needed, this API is exposed.
    """
    tax_rate: float = Field(..., ge=0, le=100, description="Tax rate percentage (e.g., 8.875)")
    tax_name: Optional[str] = Field(None, description="Tax name (e.g., 'NY Sales Tax')")


class TaxConfigResponse(BaseModel):
    """Response model for tax configuration."""
    user_id: int
    tax_rate: float
    tax_name: str
    updated_at: str


# =============================================================================
# EXPORT MODELS
# =============================================================================

class ExportFormat(str, Enum):
    """Supported export formats."""
    XML = "xml"
    # EXTENSIBILITY: Add more formats here (PDF, JSON, etc.)


class ExportRequest(BaseModel):
    """Request model for exporting an invoice."""
    format: ExportFormat = Field(ExportFormat.XML, description="Export format")


# =============================================================================
# HEALTH CHECK MODELS
# =============================================================================

class HealthCheckResponse(BaseModel):
    """Response model for health check."""
    status: str
    database_path: str
    table_counts: Dict[str, int]
    timestamp: str


# =============================================================================
# RETAINER MODELS
# =============================================================================

class RetainerCreate(BaseModel):
    """Request model for creating a retainer agreement."""
    client_id: str = Field(..., description="Client ID")
    retainer_date: str = Field(..., description="Date retainer was signed (ISO format)")
    retainer_amount: float = Field(..., gt=0, description="Retainer amount")
    retainer_reference: Optional[str] = Field(None, description="Reference number or agreement ID")
    notes: Optional[str] = Field(None, description="Additional notes")


class RetainerUpdate(BaseModel):
    """Request model for updating a retainer."""
    retainer_status: Optional[RetainerStatus] = None
    notes: Optional[str] = None


class RetainerResponse(BaseModel):
    """Response model for retainer data."""
    retainer_id: str
    client_id: str
    user_id: int
    retainer_date: str
    retainer_amount: float
    retainer_reference: Optional[str]
    retainer_status: str
    balance_remaining: float
    notes: Optional[str]
    created_at: str
    updated_at: str


class ApplyRetainerRequest(BaseModel):
    """Request model for applying retainer funds to an invoice."""
    invoice_id: str = Field(..., description="Invoice to apply retainer to")
    amount: Optional[float] = Field(None, gt=0, description="Amount to apply (defaults to full balance or invoice amount)")
    confirm: bool = Field(..., description="Must be True to confirm")


class ApplyRetainerResponse(BaseModel):
    """Response model after applying retainer to invoice."""
    retainer_id: str
    invoice_id: str
    amount_applied: float
    retainer_balance_remaining: float
    invoice_balance_remaining: float
    retainer_status: str


# =============================================================================
# CONTACT HISTORY MODELS
# =============================================================================

class ContactHistoryCreate(BaseModel):
    """Request model for logging a client communication."""
    client_id: str = Field(..., description="Client ID")
    contact_type: ContactType = Field(..., description="Type of contact")
    contact_date: str = Field(..., description="Date of contact (ISO format)")
    subject: Optional[str] = Field(None, description="Subject or topic")
    notes: Optional[str] = Field(None, description="Details of the communication")
    tags: Optional[List[str]] = Field(None, description="Tags for categorization")
    follow_up_date: Optional[str] = Field(None, description="Follow-up date if needed (ISO format)")


class ContactHistoryUpdate(BaseModel):
    """Request model for updating a contact history entry."""
    subject: Optional[str] = None
    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    follow_up_date: Optional[str] = None
    follow_up_completed: Optional[bool] = None


class ContactHistoryResponse(BaseModel):
    """Response model for contact history entry."""
    contact_id: str
    client_id: str
    user_id: int
    contact_type: str
    contact_date: str
    subject: Optional[str]
    notes: Optional[str]
    tags: Optional[List[str]]
    follow_up_date: Optional[str]
    follow_up_completed: bool
    created_at: str
    updated_at: str


class ContactHistoryListResponse(BaseModel):
    """Response model for listing contact history."""
    contacts: List[ContactHistoryResponse]
    total_count: int


class FollowUpListResponse(BaseModel):
    """Response model for listing pending follow-ups."""
    follow_ups: List[ContactHistoryResponse]
    total_count: int


# =============================================================================
# EMAIL ACTION MODELS (Agentic Email with mailto: links)
# =============================================================================

class EmailActionResponse(BaseModel):
    """
    Response model with mailto link for one-click email.

    The mailto_link can be used directly in frontend as:
    <a href="{{ mailto_link }}">Send Email</a>
    """
    subject: str
    body: str
    to_email: Optional[str]
    to_name: Optional[str]
    mailto_link: Optional[str] = Field(None, description="mailto: URL for one-click send")
    cc: Optional[str] = None
    bcc: Optional[str] = None


class ReminderActionResponse(BaseModel):
    """Enhanced reminder response with mailto link."""
    reminder_id: str
    invoice_id: str
    invoice_number: int
    client_name: str
    client_email: Optional[str]
    due_date: str
    amount_due: float
    days_overdue: int
    email_subject: str = Field(..., description="Email subject line")
    email_text: str
    mailto_link: Optional[str] = Field(None, description="mailto: URL for one-click send")


class ThanksActionResponse(BaseModel):
    """Enhanced thanks response with mailto link."""
    invoice_id: str
    invoice_number: int
    client_name: str
    client_email: Optional[str]
    amount_paid: float
    email_subject: str = Field(..., description="Email subject line")
    email_text: str
    mailto_link: Optional[str] = Field(None, description="mailto: URL for one-click send")


class ReceiptActionResponse(BaseModel):
    """Response for sending invoice/receipt email with mailto link."""
    invoice_id: str
    invoice_number: int
    client_name: str
    client_email: Optional[str]
    total: float
    email_subject: str = Field(..., description="Email subject line")
    email_text: str
    mailto_link: Optional[str] = Field(None, description="mailto: URL for one-click send")


# =============================================================================
# FEE DISCLOSURE CONFIGURATION MODELS (NY Part 1215)
# =============================================================================

class FeeDisclosureConfigUpdate(BaseModel):
    """Request model for updating fee disclosure configuration."""
    disclosure_text: Optional[str] = Field(None, description="Custom fee disclosure text")
    include_on_receipts: bool = Field(True, description="Include disclosure on receipts")


class FeeDisclosureConfigResponse(BaseModel):
    """Response model for fee disclosure configuration."""
    user_id: int
    disclosure_text: str
    include_on_receipts: bool
    updated_at: Optional[str] = None


# =============================================================================
# ERROR MODELS
# =============================================================================

class ErrorResponse(BaseModel):
    """Standard error response."""
    error: str
    detail: Optional[str] = None
    code: Optional[str] = None


# =============================================================================
# EMAIL QUEUE MODELS (v2.0.0)
# =============================================================================

class EmailStatus(str, Enum):
    """Status for email queue entries."""
    PENDING = "pending"
    APPROVED = "approved"
    SENT = "sent"
    CANCELLED = "cancelled"
    FAILED = "failed"


class EmailType(str, Enum):
    """Types of emails."""
    PAYMENT_REMINDER = "payment_reminder"
    INVOICE_DELIVERY = "invoice_delivery"
    RECEIPT = "receipt"
    THANK_YOU = "thank_you"
    CHECKIN = "checkin"
    BIRTHDAY = "birthday"
    HOLIDAY = "holiday"
    CUSTOM = "custom"


class EmailQueueCreate(BaseModel):
    """Request model for queueing an email."""
    to_email: EmailStr = Field(..., description="Recipient email address")
    to_name: Optional[str] = Field(None, description="Recipient name")
    subject: str = Field(..., min_length=1, description="Email subject")
    body: str = Field(..., min_length=1, description="Email body text")
    email_type: EmailType = Field(..., description="Type of email")
    client_id: Optional[str] = Field(None, description="Associated client ID")
    invoice_id: Optional[str] = Field(None, description="Associated invoice ID")
    requires_approval: bool = Field(True, description="Requires lawyer approval")


class EmailQueueResponse(BaseModel):
    """Response model for email queue entry."""
    queue_id: str
    user_id: int
    client_id: Optional[str]
    invoice_id: Optional[str]
    email_type: str
    subject: str
    body: str
    to_email: str
    to_name: Optional[str]
    status: str
    requires_approval: bool
    created_at: str
    approved_at: Optional[str]
    sent_at: Optional[str]


class EmailQueueListResponse(BaseModel):
    """Response model for listing email queue."""
    emails: List[EmailQueueResponse]
    pending_count: int
    needs_approval_count: int


class EmailSendResponse(BaseModel):
    """Response model after sending an email."""
    queue_id: str
    status: str
    delivery_method: str  # smtp or mailto
    mailto_link: Optional[str] = None
    error: Optional[str] = None


class EmailConfigUpdate(BaseModel):
    """Request model for updating email configuration."""
    smtp_enabled: Optional[bool] = None
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = Field(None, ge=1, le=65535)
    smtp_username: Optional[str] = None
    smtp_password: Optional[str] = None  # Will be encrypted before storage
    smtp_from_email: Optional[EmailStr] = None
    smtp_from_name: Optional[str] = None


class EmailConfigResponse(BaseModel):
    """Response model for email configuration."""
    user_id: int
    smtp_enabled: bool
    smtp_host: Optional[str]
    smtp_port: int
    smtp_username: Optional[str]
    smtp_from_email: Optional[str]
    smtp_from_name: Optional[str]
    require_approval_for: List[str]
    auto_send_enabled_for: List[str]


# =============================================================================
# CLIENT HEALTH SCORE MODELS (v2.0.0)
# =============================================================================

class HealthScoreResponse(BaseModel):
    """Response model for client health score."""
    client_id: str
    client_name: Optional[str]
    health_score: int = Field(..., ge=0, le=100)
    factor_contact_days: int
    factor_payment_prompt: int
    factor_outstanding: int
    factor_engagement: int
    calculated_at: str
    is_low: bool = False
    is_critical: bool = False


class HealthScoreListResponse(BaseModel):
    """Response model for listing health scores."""
    scores: List[HealthScoreResponse]
    total_clients: int
    low_health_count: int
    critical_health_count: int


class HealthAlertResponse(BaseModel):
    """Response model for health alerts."""
    client_id: str
    client_name: str
    email: Optional[str]
    phone: Optional[str]
    health_score: int
    severity: str  # "low" or "critical"
    suggested_action: str
    draft_checkin_email: Optional[Dict[str, str]] = None


class HealthAlertsListResponse(BaseModel):
    """Response model for listing health alerts."""
    alerts: List[HealthAlertResponse]
    total_count: int


# =============================================================================
# VOICE COMMAND MODELS (v2.0.0)
# =============================================================================

class VoiceCommandRequest(BaseModel):
    """Request model for processing a voice command."""
    text: str = Field(..., min_length=1, description="Transcribed voice command")
    session_id: Optional[str] = Field(None, description="Voice session ID")


class VoiceCommandEntity(BaseModel):
    """Extracted entity from voice command."""
    client_name: Optional[str] = None
    case_name: Optional[str] = None
    invoice_number: Optional[str] = None
    amount: Optional[float] = None
    date: Optional[str] = None
    contact_type: Optional[str] = None
    notes: Optional[str] = None


class VoiceCommandResponse(BaseModel):
    """Response model for voice command processing."""
    log_id: str
    intent: str
    confidence: float
    entities: VoiceCommandEntity
    requires_confirmation: bool = False
    confirmation_message: Optional[str] = None
    requires_disambiguation: bool = False
    disambiguation_options: Optional[List[Dict[str, Any]]] = None
    requires_approval: bool = False
    approval_id: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    message: Optional[str] = None
    error: Optional[str] = None


class VoiceConfirmRequest(BaseModel):
    """Request model for confirming a voice command."""
    log_id: str = Field(..., description="Voice command log ID")
    confirmed: bool = Field(..., description="True to confirm, False to reject")


class VoiceDisambiguateRequest(BaseModel):
    """Request model for selecting disambiguation option."""
    log_id: str = Field(..., description="Voice command log ID")
    selected_index: int = Field(..., ge=1, description="Selected option index")


class VoiceHistoryResponse(BaseModel):
    """Response model for voice command history entry."""
    log_id: str
    transcription: str
    intent: str
    confidence: float
    action_taken: str
    created_at: str


class VoiceHistoryListResponse(BaseModel):
    """Response model for listing voice command history."""
    history: List[VoiceHistoryResponse]
    total_count: int


# =============================================================================
# COMMUNICATION SUGGESTION MODELS (v2.0.0)
# =============================================================================

class CommunicationSuggestion(BaseModel):
    """Model for a communication suggestion."""
    client_id: str
    client_name: str
    email: Optional[str]
    phone: Optional[str]
    suggestion_type: str  # checkin, birthday, holiday, re_engagement
    priority: str  # high, medium, low
    days_since_contact: Optional[int]
    reason: str
    draft_email: Optional[Dict[str, str]] = None  # {subject, body}


class CommunicationSuggestionsResponse(BaseModel):
    """Response model for communication suggestions."""
    active_clients_needing_checkin: List[CommunicationSuggestion]
    upcoming_birthdays: List[CommunicationSuggestion]
    upcoming_holidays: List[Dict[str, Any]]
    dormant_re_engagement: List[CommunicationSuggestion]
    total_suggestions: int


# =============================================================================
# DOCUMENT TEMPLATE MODELS (v2.0.0)
# =============================================================================

class DocumentType(str, Enum):
    """Types of legal documents."""
    ENGAGEMENT_LETTER = "engagement_letter"
    CLOSING_LETTER = "closing_letter"
    FEE_AGREEMENT = "fee_agreement"
    STATUS_UPDATE = "status_update"


class DocumentGenerateRequest(BaseModel):
    """Request model for generating a document."""
    document_type: DocumentType = Field(..., description="Type of document")
    client_id: str = Field(..., description="Client ID")
    matter_description: Optional[str] = Field(None, description="Matter description")

    # For engagement letters
    fee_arrangement: Optional[str] = Field(None, description="hourly, fixed, or contingency")
    hourly_rate: Optional[float] = Field(None, ge=0)
    fixed_fee: Optional[float] = Field(None, ge=0)
    retainer_amount: Optional[float] = Field(None, ge=0)
    scope_of_work: Optional[str] = None

    # For closing letters
    outcome_summary: Optional[str] = None

    # For status updates
    status_update: Optional[str] = None
    next_steps: Optional[str] = None


class DocumentGenerateResponse(BaseModel):
    """Response model for generated document."""
    document_type: str
    title: str
    content: str
    client_name: str
    generated_at: str


class DocumentTemplateInfo(BaseModel):
    """Information about an available document template."""
    type: str
    name: str
    description: str


class DocumentTemplateListResponse(BaseModel):
    """Response model for listing available templates."""
    templates: List[DocumentTemplateInfo]


# =============================================================================
# UNBILLED WORK DETECTION MODELS (v2.0.0)
# =============================================================================

class UnbilledWorkInfo(BaseModel):
    """Information about detected unbilled work."""
    bhr_hours: float
    invoice_hours: float
    difference: float
    billing_type: str
    warning_level: str  # info, warning, alert
    message: str
    already_claimed_hours: float = 0


class UnbilledWorkCheckResponse(BaseModel):
    """Response model for unbilled work check."""
    case_id: str
    has_unbilled: bool
    unbilled_info: Optional[UnbilledWorkInfo] = None
    bhr_sessions: List[Dict[str, Any]] = []


# =============================================================================
# HOLIDAY CALENDAR MODELS (v2.0.0)
# =============================================================================

class HolidayCreate(BaseModel):
    """Request model for creating a holiday entry."""
    holiday_name: str = Field(..., min_length=1)
    month: int = Field(..., ge=1, le=12)
    day: int = Field(..., ge=1, le=31)
    send_days_before: int = Field(0, ge=0, le=30)
    email_template_key: Optional[str] = None


class HolidayResponse(BaseModel):
    """Response model for holiday entry."""
    id: str
    holiday_name: str
    month: int
    day: int
    send_days_before: int
    email_template_key: Optional[str]
    enabled: bool


class HolidayListResponse(BaseModel):
    """Response model for listing holidays."""
    holidays: List[HolidayResponse]
    total_count: int


# =============================================================================
# EXTENDED CLIENT MODELS (v2.0.0)
# =============================================================================

class ClientCreateExtended(ClientCreate):
    """Extended client creation with v2.0.0 fields."""
    date_of_birth: Optional[str] = Field(None, description="Date of birth (YYYY-MM-DD or MM-DD)")
    email_opt_out: bool = Field(False, description="Opt out of marketing emails")
    notification_frequency: str = Field("immediate", description="immediate, daily, or weekly")


class ClientResponseExtended(ClientResponse):
    """Extended client response with v2.0.0 fields."""
    date_of_birth: Optional[str] = None
    email_opt_out: bool = False
    notification_frequency: str = "immediate"
    health_score: Optional[int] = None
    days_since_contact: Optional[int] = None
