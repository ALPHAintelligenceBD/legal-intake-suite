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

    # EXTENSIBILITY: Add more client fields as needed


class ClientUpdate(BaseModel):
    """Request model for updating a client."""
    client_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    work_type: Optional[str] = None
    payment_terms_days: Optional[int] = Field(None, ge=1)

    # EXTENSIBILITY: Add more client fields as needed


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
# ERROR MODELS
# =============================================================================

class ErrorResponse(BaseModel):
    """Standard error response."""
    error: str
    detail: Optional[str] = None
    code: Optional[str] = None
