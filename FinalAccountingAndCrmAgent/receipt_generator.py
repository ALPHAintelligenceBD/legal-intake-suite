"""
receipt_generator.py - XML Receipt Generation
==============================================
Generates XML receipts following NY legal billing standards.

Features:
- Itemized billing (no block billing per NY standards)
- Complete invoice details
- Law firm and client information
- Matter/case reference
- Payment status and history

Target Users: New York Solo Lawyers
NOTE: Extend jurisdiction here for other states/countries

Author: BHR Receipt Agent
Version: 1.0.0
"""

import xml.etree.ElementTree as ET
from xml.dom import minidom
from datetime import datetime
from typing import Optional, List, Dict, Any
import html
import logging

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("ReceiptGenerator")

# XML namespace and schema info
# NOTE: These can be updated to match specific NY legal billing standards
XML_VERSION = "1.0"
XML_ENCODING = "UTF-8"


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def escape_xml(text: Optional[str]) -> str:
    """
    Safely escape text for XML content.

    Args:
        text: Text to escape (can be None)

    Returns:
        str: Escaped text or empty string
    """
    if text is None:
        return ""
    return html.escape(str(text))


def format_currency(amount: Optional[float]) -> str:
    """
    Format a float as currency string.

    Args:
        amount: Amount to format

    Returns:
        str: Formatted amount (e.g., "1925.00")
    """
    if amount is None:
        return "0.00"
    return f"{amount:.2f}"


def prettify_xml(elem: ET.Element) -> str:
    """
    Return a pretty-printed XML string for the Element.

    Args:
        elem: XML Element to prettify

    Returns:
        str: Pretty-printed XML string
    """
    rough_string = ET.tostring(elem, encoding="unicode")
    reparsed = minidom.parseString(rough_string)
    return reparsed.toprettyxml(indent="  ", encoding=None)


# =============================================================================
# DATA CLASSES (for structured input)
# =============================================================================

class LawFirmInfo:
    """Law firm information for receipt header."""

    def __init__(
        self,
        name: str,
        address: Optional[str] = None,
        phone: Optional[str] = None,
        email: Optional[str] = None,
        bar_number: Optional[str] = None,  # NY Bar Number (optional)
    ):
        self.name = name
        self.address = address
        self.phone = phone
        self.email = email
        self.bar_number = bar_number


class ClientInfo:
    """Client information for receipt."""

    def __init__(
        self,
        name: str,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        address: Optional[str] = None,
    ):
        self.name = name
        self.email = email
        self.phone = phone
        self.address = address


class MatterInfo:
    """Case/matter information for receipt."""

    def __init__(
        self,
        case_id: str,
        case_title: Optional[str] = None,
        matter_type: Optional[str] = None,
    ):
        self.case_id = case_id
        self.case_title = case_title
        self.matter_type = matter_type


class LineItem:
    """Invoice line item - itemized per NY standards."""

    def __init__(
        self,
        description: str,
        service_date: Optional[str] = None,
        billing_type: str = "HOURLY",
        hours: Optional[float] = None,
        hourly_rate: Optional[float] = None,
        fixed_amount: Optional[float] = None,
        amount: float = 0.0,
    ):
        self.description = description
        self.service_date = service_date
        self.billing_type = billing_type
        self.hours = hours
        self.hourly_rate = hourly_rate
        self.fixed_amount = fixed_amount
        self.amount = amount


class InvoiceSummary:
    """Invoice financial summary."""

    def __init__(
        self,
        subtotal: float,
        tax_rate: float = 0.0,
        tax_amount: float = 0.0,
        total: float = 0.0,
        amount_paid: float = 0.0,
        balance_due: Optional[float] = None,
        payment_status: str = "unpaid",
    ):
        self.subtotal = subtotal
        self.tax_rate = tax_rate
        self.tax_amount = tax_amount
        self.total = total
        self.amount_paid = amount_paid
        self.balance_due = balance_due if balance_due is not None else (total - amount_paid)
        self.payment_status = payment_status


# =============================================================================
# XML RECEIPT GENERATOR
# =============================================================================

def generate_xml_receipt(
    invoice_number: int,
    invoice_date: str,
    due_date: str,
    payment_terms: str,
    law_firm: LawFirmInfo,
    client: ClientInfo,
    matter: MatterInfo,
    line_items: List[LineItem],
    summary: InvoiceSummary,
    work_summary: Optional[str] = None,
    notes: Optional[str] = None,
    fee_disclosure_text: Optional[str] = None,
) -> str:
    """
    Generate an XML receipt following NY legal billing standards.

    Key features:
    - Itemized line items (no block billing)
    - Each task separately described with date
    - Complete payment information
    - Professional format suitable for client billing

    Args:
        invoice_number: Invoice number (e.g., 1, 2, 3)
        invoice_date: Date of invoice (ISO format)
        due_date: Due date (ISO format)
        payment_terms: Payment terms (e.g., "Net 30")
        law_firm: Law firm information
        client: Client information
        matter: Case/matter information
        line_items: List of itemized line items
        summary: Financial summary
        work_summary: Optional work summary text
        notes: Optional additional notes

    Returns:
        str: Pretty-printed XML string
    """
    # Create root element
    root = ET.Element("LegalInvoice")

    # Add XML comment about NY standards
    # NOTE: Extend jurisdiction here for other states/countries (currently NY)

    # =================================================================
    # INVOICE HEADER
    # =================================================================
    header = ET.SubElement(root, "InvoiceHeader")
    ET.SubElement(header, "InvoiceNumber").text = f"INV-{invoice_number:03d}"
    ET.SubElement(header, "InvoiceDate").text = escape_xml(invoice_date)
    ET.SubElement(header, "DueDate").text = escape_xml(due_date)
    ET.SubElement(header, "PaymentTerms").text = escape_xml(payment_terms)

    # =================================================================
    # LAW FIRM INFORMATION
    # =================================================================
    firm_elem = ET.SubElement(root, "LawFirm")
    ET.SubElement(firm_elem, "Name").text = escape_xml(law_firm.name)
    if law_firm.address:
        ET.SubElement(firm_elem, "Address").text = escape_xml(law_firm.address)
    if law_firm.phone:
        ET.SubElement(firm_elem, "Phone").text = escape_xml(law_firm.phone)
    if law_firm.email:
        ET.SubElement(firm_elem, "Email").text = escape_xml(law_firm.email)
    if law_firm.bar_number:
        # NY Bar Number - optional but good practice
        ET.SubElement(firm_elem, "BarNumber").text = escape_xml(law_firm.bar_number)

    # =================================================================
    # CLIENT INFORMATION
    # =================================================================
    client_elem = ET.SubElement(root, "Client")
    ET.SubElement(client_elem, "Name").text = escape_xml(client.name)
    if client.email:
        ET.SubElement(client_elem, "Email").text = escape_xml(client.email)
    if client.phone:
        ET.SubElement(client_elem, "Phone").text = escape_xml(client.phone)
    if client.address:
        ET.SubElement(client_elem, "Address").text = escape_xml(client.address)

    # =================================================================
    # MATTER/CASE INFORMATION
    # =================================================================
    matter_elem = ET.SubElement(root, "Matter")
    ET.SubElement(matter_elem, "CaseId").text = escape_xml(matter.case_id)
    if matter.case_title:
        ET.SubElement(matter_elem, "CaseTitle").text = escape_xml(matter.case_title)
    if matter.matter_type:
        ET.SubElement(matter_elem, "MatterType").text = escape_xml(matter.matter_type)

    # =================================================================
    # SERVICES (ITEMIZED LINE ITEMS)
    # =================================================================
    # Per NY legal billing standards: no block billing
    # Each task should be separately described with its date
    services_elem = ET.SubElement(root, "Services")

    for item in line_items:
        line_elem = ET.SubElement(services_elem, "LineItem")

        if item.service_date:
            ET.SubElement(line_elem, "Date").text = escape_xml(item.service_date)

        ET.SubElement(line_elem, "Description").text = escape_xml(item.description)
        ET.SubElement(line_elem, "BillingType").text = escape_xml(item.billing_type)

        if item.billing_type == "HOURLY":
            if item.hours is not None:
                ET.SubElement(line_elem, "Hours").text = format_currency(item.hours)
            if item.hourly_rate is not None:
                ET.SubElement(line_elem, "Rate").text = format_currency(item.hourly_rate)
        else:  # FIXED
            if item.fixed_amount is not None:
                ET.SubElement(line_elem, "FixedAmount").text = format_currency(item.fixed_amount)

        ET.SubElement(line_elem, "Amount").text = format_currency(item.amount)

    # =================================================================
    # FINANCIAL SUMMARY
    # =================================================================
    summary_elem = ET.SubElement(root, "Summary")
    ET.SubElement(summary_elem, "Subtotal").text = format_currency(summary.subtotal)
    ET.SubElement(summary_elem, "TaxRate").text = format_currency(summary.tax_rate)
    ET.SubElement(summary_elem, "TaxAmount").text = format_currency(summary.tax_amount)
    ET.SubElement(summary_elem, "Total").text = format_currency(summary.total)
    ET.SubElement(summary_elem, "AmountPaid").text = format_currency(summary.amount_paid)
    ET.SubElement(summary_elem, "BalanceDue").text = format_currency(summary.balance_due)
    ET.SubElement(summary_elem, "PaymentStatus").text = escape_xml(summary.payment_status)

    # =================================================================
    # WORK SUMMARY (Auto-generated from billable_reports)
    # =================================================================
    if work_summary:
        work_elem = ET.SubElement(root, "WorkSummary")
        work_elem.text = escape_xml(work_summary)

    # =================================================================
    # ADDITIONAL NOTES
    # =================================================================
    if notes:
        notes_elem = ET.SubElement(root, "Notes")
        notes_elem.text = escape_xml(notes)

    # =================================================================
    # FEE DISCLOSURE (NY Part 1215 Compliance)
    # =================================================================
    if fee_disclosure_text:
        disclosure_elem = ET.SubElement(root, "FeeDisclosure")
        ET.SubElement(disclosure_elem, "Jurisdiction").text = "New York"
        ET.SubElement(disclosure_elem, "Regulation").text = "22 NYCRR Part 1215"
        ET.SubElement(disclosure_elem, "Text").text = escape_xml(fee_disclosure_text)

    # =================================================================
    # METADATA
    # =================================================================
    meta_elem = ET.SubElement(root, "Metadata")
    ET.SubElement(meta_elem, "GeneratedAt").text = datetime.utcnow().isoformat() + "Z"
    ET.SubElement(meta_elem, "Jurisdiction").text = "New York"
    # NOTE: Extend jurisdiction here for other states/countries
    ET.SubElement(meta_elem, "Currency").text = "USD"
    ET.SubElement(meta_elem, "Generator").text = "BHR Receipt Agent v1.0.0"

    # Generate pretty XML
    xml_string = prettify_xml(root)

    # Add XML declaration if not present
    if not xml_string.startswith("<?xml"):
        xml_string = f'<?xml version="{XML_VERSION}" encoding="{XML_ENCODING}"?>\n{xml_string}'

    logger.info(f"Generated XML receipt for Invoice #{invoice_number}")
    return xml_string


def generate_professional_receipt_html(
    invoice_number: int,
    invoice_date: str,
    due_date: str,
    payment_terms: str,
    law_firm: LawFirmInfo,
    client: ClientInfo,
    matter: MatterInfo,
    line_items: List[LineItem],
    summary: InvoiceSummary,
    work_summary: Optional[str] = None,
    notes: Optional[str] = None,
    fee_disclosure_text: Optional[str] = None,
) -> str:
    """
    Generate a professional HTML receipt.

    Designed for clean printing (A4/Letter) and browser viewing.
    """
    # CSS Styles for Professional Receipt
    css_styles = """
    @page { size: A4; margin: 0; }
    body { 
        font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; 
        color: #333; 
        line-height: 1.6; 
        width: 210mm; 
        min-height: 297mm; 
        padding: 20mm; 
        margin: 0 auto; 
        box-sizing: border-box;
        background: white;
    }
    @media screen {
        body {
            box-shadow: 0 0 15px rgba(0,0,0,0.1);
            margin: 20px auto;
        }
    }
    .header { border-bottom: 2px solid #eee; padding-bottom: 20px; margin-bottom: 40px; display: flex; justify-content: space-between; align-items: flex-start; }
    .firm-info { max-width: 60%; }
    .firm-info h1 { margin: 0 0 5px 0; color: #2c3e50; font-size: 24px; }
    .firm-info p { margin: 0; font-size: 14px; color: #7f8c8d; }
    .invoice-title { text-align: right; }
    .invoice-title h2 { margin: 0; color: #2c3e50; font-size: 32px; text-transform: uppercase; letter-spacing: 1px; }
    .invoice-meta { margin-top: 10px; font-size: 14px; }
    .invoice-meta div { margin-bottom: 3px; }
    .invoice-info-grid { display: flex; justify-content: space-between; margin-bottom: 40px; gap: 40px; }
    .info-box { flex: 1; }
    .info-box h3 { font-size: 12px; text-transform: uppercase; color: #95a5a6; margin-bottom: 10px; border-bottom: 1px solid #eee; padding-bottom: 5px; }
    .info-box p { margin: 0 0 5px 0; font-size: 14px; }
    .info-box strong { color: #2c3e50; }
    table { width: 100%; border-collapse: collapse; margin-bottom: 30px; }
    th { text-align: left; padding: 12px 8px; border-bottom: 2px solid #eee; font-size: 12px; text-transform: uppercase; color: #95a5a6; }
    td { padding: 12px 8px; border-bottom: 1px solid #eee; font-size: 14px; vertical-align: top; }
    .col-desc { width: 45%; }
    .col-date { width: 15%; }
    .col-type { width: 10%; }
    .col-rate { width: 15%; text-align: right; }
    .col-amount { width: 15%; text-align: right; }
    .totals { width: 300px; margin-left: auto; }
    .total-row { display: flex; justify-content: space-between; padding: 8px 0; border-bottom: 1px solid #eee; font-size: 14px; }
    .total-row.final { border-top: 2px solid #2c3e50; border-bottom: none; font-weight: bold; font-size: 16px; color: #2c3e50; margin-top: 10px; padding-top: 15px; }
    .notes-section { margin-top: 40px; padding-top: 20px; border-top: 1px solid #eee; font-size: 13px; color: #7f8c8d; }
    .notes-section h4 { margin: 0 0 10px 0; font-size: 12px; text-transform: uppercase; color: #95a5a6; }
    .fee-disclosure { margin-top: 40px; padding: 15px; border: 1px solid #ddd; background: #f9f9f9; font-size: 11px; line-height: 1.5; color: #555; }
    .fee-disclosure h4 { margin: 0 0 10px; font-size: 11px; text-transform: uppercase; color: #333; font-weight: bold; }
    .fee-disclosure p { margin: 0; white-space: pre-line; }
    .payment-status { display: inline-block; padding: 4px 8px; border-radius: 4px; font-size: 12px; font-weight: bold; text-transform: uppercase; }
    .status-paid { background: #d1fae5; color: #065f46; }
    .status-unpaid { background: #fee2e2; color: #991b1b; }
    .status-partial { background: #ffedd5; color: #9a3412; }
    .footer { margin-top: 60px; text-align: center; font-size: 12px; color: #bdc3c7; }
    @media print {
        body { padding: 20mm; max-width: 210mm; box-shadow: none; margin: 0; }
        .footer { position: fixed; bottom: 10mm; left: 0; right: 0; } 
    }
    """

    # Helper to prevent None
    def s(val): return html.escape(str(val)) if val else ""
    def c(val): return format_currency(val)

    # Build HTML
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>Invoice #{invoice_number}</title>
        <style>{css_styles}</style>
    </head>
    <body>
        <div class="header">
            <div class="firm-info">
                <h1>{s(law_firm.name)}</h1>
                <p>{s(law_firm.address)}</p>
                <p>{s(law_firm.email)} | {s(law_firm.phone)}</p>
            </div>
            <div class="invoice-title">
                <h2>Receipt</h2>
                <div class="invoice-meta">
                    <div><strong>Invoice #:</strong> INV-{invoice_number:03d}</div>
                    <div><strong>Date:</strong> {s(invoice_date)}</div>
                    <div><strong>Due Date:</strong> {s(due_date)}</div>
                </div>
            </div>
        </div>

        <div class="invoice-info-grid">
            <div class="info-box">
                <h3>Bill To</h3>
                <p><strong>{s(client.name)}</strong></p>
                <p>{s(client.address)}</p>
                <p>{s(client.email)}</p>
            </div>
            <div class="info-box">
                <h3>Matter / Case</h3>
                <p><strong>{s(matter.case_title)}</strong></p>
                <p>ID: {s(matter.case_id)}</p>
                <p>Type: {s(matter.matter_type)}</p>
            </div>
        </div>

        <table>
            <thead>
                <tr>
                    <th class="col-date">Date</th>
                    <th class="col-desc">Description</th>
                    <th class="col-type">Type</th>
                    <th class="col-rate">Rate/Hrs</th>
                    <th class="col-amount">Amount</th>
                </tr>
            </thead>
            <tbody>
    """

    for item in line_items:
        # Fix floating point precision in display
        hours_display = f"{item.hours:.2f}" if item.hours is not None else "0.00"
        rate_text = f"${c(item.hourly_rate)}/hr x {hours_display}h" if item.billing_type == 'HOURLY' else "Fixed Price"
        
        html_content += f"""
                <tr>
                    <td>{s(item.service_date)}</td>
                    <td>{s(item.description)}</td>
                    <td>{s(item.billing_type)}</td>
                    <td style="text-align: right;">{rate_text}</td>
                    <td style="text-align: right;">${c(item.amount)}</td>
                </tr>
        """

    payment_status_class = f"status-{summary.payment_status.lower()}"
    
    html_content += f"""
            </tbody>
        </table>

        <div class="totals">
            <div class="total-row">
                <span>Subtotal:</span>
                <span>${c(summary.subtotal)}</span>
            </div>
            <div class="total-row">
                <span>Tax ({summary.tax_rate}%):</span>
                <span>${c(summary.tax_amount)}</span>
            </div>
            <div class="total-row final">
                <span>Total:</span>
                <span>${c(summary.total)}</span>
            </div>
            <div class="total-row" style="color: #7f8c8d; margin-top: 10px;">
                <span>Amount Paid:</span>
                <span>${c(summary.amount_paid)}</span>
            </div>
            <div class="total-row" style="font-weight: bold;">
                <span>Balance Due:</span>
                <span>${c(summary.balance_due)}</span>
            </div>
            <div class="total-row" style="border: none; margin-top: 10px; justify-content: flex-end;">
                <span class="payment-status {payment_status_class}">{s(summary.payment_status)}</span>
            </div>
        </div>

        {(f'<div class="notes-section"><h4>Notes</h4><p>{s(notes)}</p></div>' if notes else '')}

        {(f'<div class="fee-disclosure"><h4>Fee Disclosure Notice</h4><p>{s(fee_disclosure_text)}</p></div>' if fee_disclosure_text else '')}

        <div class="footer">
            <p>Thank you for your business. Payment is due within {payment_terms.replace("Net ", "")} days.</p>
        </div>
    </body>
    </html>
    """
    return html_content


# =============================================================================
# CONVENIENCE FUNCTION FOR ROUTER
# =============================================================================

def generate_receipt_from_data(
    invoice_data: Dict[str, Any],
    format: str = 'xml',
    fee_disclosure_text: Optional[str] = None,
) -> str:
    """
    Generate a receipt from invoice data dictionary.

    Args:
        invoice_data: Dictionary containing invoice details
        format: 'xml' or 'html'
        fee_disclosure_text: Optional NY Part 1215 fee disclosure text

    Returns:
        str: Receipt string (XML or HTML)
    """
    # Build LawFirmInfo
    law_firm = LawFirmInfo(
        name=invoice_data.get("lawyer_name", "Law Firm"),
        email=invoice_data.get("lawyer_email"),
        phone=invoice_data.get("lawyer_phone"),
        address=invoice_data.get("lawyer_address"),
        bar_number=invoice_data.get("lawyer_bar_number"),
    )

    # Build ClientInfo
    client = ClientInfo(
        name=invoice_data.get("client_name", "Client"),
        email=invoice_data.get("client_email"),
        phone=invoice_data.get("client_phone"),
        address=invoice_data.get("client_address"),
    )

    # Build MatterInfo
    matter = MatterInfo(
        case_id=invoice_data.get("case_id", "CASE-001"),
        case_title=invoice_data.get("case_title"),
        matter_type=invoice_data.get("matter_type"),
    )

    # Build LineItems
    line_items = []
    for item_data in invoice_data.get("line_items", []):
        line_items.append(LineItem(
            description=item_data.get("description", "Legal services"),
            service_date=item_data.get("service_date"),
            billing_type=item_data.get("billing_type", "HOURLY"),
            hours=item_data.get("hours"),
            hourly_rate=item_data.get("hourly_rate"),
            fixed_amount=item_data.get("fixed_amount"),
            amount=item_data.get("amount", 0.0),
        ))

    # Build InvoiceSummary
    total = invoice_data.get("total", 0.0)
    amount_paid = invoice_data.get("amount_paid", 0.0)
    summary = InvoiceSummary(
        subtotal=invoice_data.get("subtotal", 0.0),
        tax_rate=invoice_data.get("tax_rate", 0.0),
        tax_amount=invoice_data.get("tax_amount", 0.0),
        total=total,
        amount_paid=amount_paid,
        balance_due=total - amount_paid,
        payment_status=invoice_data.get("payment_status", "unpaid"),
    )

    # Payment terms
    payment_terms_days = invoice_data.get("payment_terms_days", 30)
    payment_terms = f"Net {payment_terms_days}"

    args = {
        "invoice_number": invoice_data.get("invoice_number", 1),
        "invoice_date": invoice_data.get("invoice_date", datetime.utcnow().strftime("%Y-%m-%d")),
        "due_date": invoice_data.get("due_date", ""),
        "payment_terms": payment_terms,
        "law_firm": law_firm,
        "client": client,
        "matter": matter,
        "line_items": line_items,
        "summary": summary,
        "work_summary": invoice_data.get("work_summary"),
        "notes": invoice_data.get("notes"),
        "fee_disclosure_text": fee_disclosure_text,
    }

    if format.lower() == 'html':
        return generate_professional_receipt_html(**args)
    else:
        return generate_xml_receipt(**args)


# =============================================================================
# EXAMPLE / TEST
# =============================================================================

if __name__ == "__main__":
    # Example usage
    example_data = {
        "invoice_number": 1,
        "invoice_date": "2024-01-15",
        "due_date": "2024-02-14",
        "payment_terms_days": 30,
        "lawyer_name": "John Smith, Esq.",
        "lawyer_email": "john.smith@lawfirm.com",
        "lawyer_phone": "(212) 555-0100",
        "client_name": "Acme Corporation",
        "client_email": "billing@acme.com",
        "client_phone": "(212) 555-0200",
        "case_id": "ACME-2024-001",
        "case_title": "Contract Review - Vendor Agreement",
        "matter_type": "Contract",
        "line_items": [
            {
                "description": "Legal research on contract provisions",
                "service_date": "2024-01-10",
                "billing_type": "HOURLY",
                "hours": 2.5,
                "hourly_rate": 350.00,
                "amount": 875.00,
            },
            {
                "description": "Draft contract review memorandum",
                "service_date": "2024-01-12",
                "billing_type": "HOURLY",
                "hours": 3.0,
                "hourly_rate": 350.00,
                "amount": 1050.00,
            },
        ],
        "subtotal": 1925.00,
        "tax_rate": 0.0,
        "tax_amount": 0.0,
        "total": 1925.00,
        "amount_paid": 0.0,
        "payment_status": "unpaid",
        "work_summary": "Reviewed vendor agreement contract provisions and prepared legal memorandum outlining key terms and recommendations.",
    }

    print("Generating HTML Receipt...")
    html_receipt = generate_receipt_from_data(example_data, format='html')
    with open("test_receipt.html", "w") as f:
        f.write(html_receipt)
    print("Done. Saved to test_receipt.html")

