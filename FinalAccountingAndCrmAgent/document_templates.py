"""
document_templates.py - Legal Document Generation Templates
============================================================
Generates legal documents for client communications.

Documents:
- Engagement Letter
- Closing Letter (Matter Conclusion)
- Fee Agreement
- Status Update Letter

All documents include NY Part 1215 fee disclosures where applicable.

Target Users: New York Solo Lawyers
Author: BHR Receipt Agent
Version: 2.0.0
"""

import os
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

# =============================================================================
# CONFIGURATION
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("DocumentTemplates")

# NY Part 1215 Fee Disclosure (required for engagement letters)
NY_PART_1215_DISCLOSURE = """
STATEMENT OF CLIENT'S RIGHTS
(Pursuant to 22 NYCRR Part 1215)

1. You are entitled to be treated with courtesy and consideration at all times by your lawyer and the other lawyers and non-lawyer personnel in your lawyer's office.

2. You are entitled to have your attorney handle your legal matter competently and diligently, in accordance with the highest standards of the profession. If you are not satisfied with how your matter is being handled, you have the right to withdraw from the attorney-client relationship at any time (court approval may be required in some matters and your attorney may have a claim against you for the value of services rendered to you up to the point of discharge).

3. You are entitled to your lawyer's independent professional judgment and undivided loyalty uncompromised by conflicts of interest.

4. You are entitled to be charged a reasonable fee and to have your lawyer explain at the outset how the fee will be computed and the manner and frequency of billing. You are entitled to request and receive a written itemized bill from your attorney at reasonable intervals. You may refuse to enter into any fee arrangement that you find unsatisfactory.

5. You are entitled to have your questions and concerns addressed in a prompt manner and to have your telephone calls returned promptly.

6. You are entitled to be kept informed as to the status of your matter and to request and receive copies of papers. You are entitled to sufficient information to allow you to participate meaningfully in the development of your matter.

7. You are entitled to have your legitimate objectives respected by your attorney, including whether or not to settle your matter (court approval of a settlement is required in some matters).

8. You have the right to privacy in your dealings with your lawyer and to have your secrets and confidences preserved to the extent permitted by law.

9. You are entitled to have your attorney conduct himself or herself ethically in accordance with the Code of Professional Responsibility.

10. You may not be refused representation on the basis of race, creed, color, religion, sex, sexual orientation, age, national origin or disability.
"""


# =============================================================================
# ENGAGEMENT LETTER
# =============================================================================

def generate_engagement_letter(
    client_name: str,
    client_address: str,
    lawyer_name: str,
    firm_name: str,
    firm_address: str,
    matter_description: str,
    fee_arrangement: str,  # "hourly", "fixed", "contingency"
    hourly_rate: Optional[float] = None,
    fixed_fee: Optional[float] = None,
    retainer_amount: Optional[float] = None,
    scope_of_work: Optional[str] = None,
    date: Optional[str] = None,
) -> Dict[str, str]:
    """
    Generate an engagement letter for new client representation.

    Includes NY Part 1215 Statement of Client's Rights.

    Args:
        client_name: Client's full name
        client_address: Client's address
        lawyer_name: Attorney's name
        firm_name: Law firm name
        firm_address: Firm address
        matter_description: Description of the legal matter
        fee_arrangement: Type of fee arrangement
        hourly_rate: Rate per hour (for hourly)
        fixed_fee: Fixed fee amount (for fixed fee)
        retainer_amount: Initial retainer required
        scope_of_work: Detailed scope description
        date: Letter date (defaults to today)

    Returns:
        Dict with title and content
    """
    if date is None:
        date = datetime.now().strftime("%B %d, %Y")

    # Build fee description
    if fee_arrangement == "hourly":
        fee_desc = f"""Legal services will be billed at the rate of ${hourly_rate:.2f} per hour. You will be billed monthly for services rendered. Time is billed in increments of one-tenth of an hour (6 minutes).

In addition to attorney time, you will be responsible for reimbursement of out-of-pocket costs and expenses incurred on your behalf, including but not limited to: filing fees, court costs, photocopying, postage, travel expenses, and expert witness fees."""
    elif fee_arrangement == "fixed":
        fee_desc = f"""The total fee for this matter will be ${fixed_fee:.2f}, payable as follows: [PAYMENT SCHEDULE].

This fixed fee covers the scope of work described above. Any work outside this scope will be billed separately at our standard hourly rates."""
    else:
        fee_desc = "[FEE ARRANGEMENT DETAILS TO BE INSERTED]"

    # Retainer section
    retainer_section = ""
    if retainer_amount:
        retainer_section = f"""
RETAINER
--------
To commence representation, we require an initial retainer of ${retainer_amount:.2f}. This retainer will be deposited in our Attorney Trust Account (IOLA account) and applied against legal fees and costs as they are incurred. You will receive monthly billing statements showing fees earned and deductions from the retainer. When the retainer is depleted to ${retainer_amount * 0.25:.2f}, you will be asked to replenish it to the original amount.
"""

    # Scope of work
    scope_section = scope_of_work or "[DETAILED SCOPE OF WORK TO BE INSERTED]"

    letter = f"""{firm_name}
{firm_address}

{date}

{client_name}
{client_address}

Re: Engagement Letter - {matter_description}

Dear {client_name}:

Thank you for choosing {firm_name} to represent you. This letter confirms the terms of our engagement and sets forth our mutual responsibilities.

SCOPE OF REPRESENTATION
-----------------------
We have agreed to represent you in connection with the following matter:

{scope_section}

Our representation is limited to the matter described above. Any additional legal work outside this scope will require a separate engagement agreement.

FEE ARRANGEMENT
---------------
{fee_desc}
{retainer_section}
BILLING AND PAYMENT
-------------------
Invoices are issued monthly and are due upon receipt. Accounts unpaid after 30 days may be subject to interest charges. If your account becomes significantly past due, we reserve the right to cease work on your matter until the account is brought current.

TERMINATION
-----------
Either party may terminate this engagement at any time upon written notice. Upon termination, you will be responsible for fees and costs incurred up to the date of termination. Court approval may be required for withdrawal in pending litigation matters.

COMMUNICATION
-------------
We encourage open communication. Please keep us informed of any developments in your matter and provide requested documents promptly. We will keep you informed of significant developments and respond to your inquiries within a reasonable time.

CLIENT RESPONSIBILITIES
-----------------------
You agree to:
- Provide complete and accurate information
- Respond promptly to our requests for information or documents
- Keep us informed of any address or contact information changes
- Pay invoices in a timely manner

CONFLICTS OF INTEREST
---------------------
Based on the information you have provided, we have conducted a conflicts check and determined that we can represent you in this matter without a conflict of interest.

STATEMENT OF CLIENT'S RIGHTS
----------------------------
Attached to this letter is the Statement of Client's Rights pursuant to 22 NYCRR Part 1215. Please read this statement carefully.

If you agree to these terms, please sign and return a copy of this letter. We look forward to working with you.

Very truly yours,


____________________________
{lawyer_name}
{firm_name}

AGREED AND ACCEPTED:

____________________________     _____________
{client_name}                    Date

{'-' * 60}

{NY_PART_1215_DISCLOSURE}
"""

    return {
        "title": f"Engagement Letter - {matter_description}",
        "content": letter,
        "type": "engagement_letter",
    }


# =============================================================================
# CLOSING LETTER
# =============================================================================

def generate_closing_letter(
    client_name: str,
    client_address: str,
    lawyer_name: str,
    firm_name: str,
    firm_address: str,
    matter_description: str,
    outcome_summary: str,
    file_retention_years: int = 7,
    date: Optional[str] = None,
) -> Dict[str, str]:
    """
    Generate a closing letter for concluded matters.

    Args:
        client_name: Client's name
        client_address: Client's address
        lawyer_name: Attorney's name
        firm_name: Firm name
        firm_address: Firm address
        matter_description: Description of the matter
        outcome_summary: Summary of the outcome
        file_retention_years: Years to retain file
        date: Letter date

    Returns:
        Dict with title and content
    """
    if date is None:
        date = datetime.now().strftime("%B %d, %Y")

    letter = f"""{firm_name}
{firm_address}

{date}

{client_name}
{client_address}

Re: Closing Letter - {matter_description}

Dear {client_name}:

This letter confirms that our representation of you in connection with the above-referenced matter has concluded.

OUTCOME SUMMARY
---------------
{outcome_summary}

FILE CLOSURE
------------
Your file will now be closed and placed in our storage facility. Pursuant to our firm's record retention policy, we will retain your file for a period of {file_retention_years} years from the date of this letter, after which the file may be destroyed without further notice to you.

ORIGINAL DOCUMENTS
------------------
Please let us know if you would like us to return any original documents from your file. Otherwise, they will be retained with your file.

FINAL BILLING
-------------
Enclosed please find our final invoice for services rendered. If you have any questions about the charges, please do not hesitate to contact us.

FUTURE MATTERS
--------------
Please note that our representation of you is limited to the matter described above. If you require legal assistance with other matters in the future, please contact us and we will be happy to discuss whether we can assist you.

We appreciate the opportunity to have served you. If you have any questions, please feel free to contact us.

Very truly yours,


____________________________
{lawyer_name}
{firm_name}
"""

    return {
        "title": f"Closing Letter - {matter_description}",
        "content": letter,
        "type": "closing_letter",
    }


# =============================================================================
# FEE AGREEMENT
# =============================================================================

def generate_fee_agreement(
    client_name: str,
    lawyer_name: str,
    firm_name: str,
    matter_description: str,
    fee_type: str,  # "hourly", "fixed", "contingency"
    hourly_rate: Optional[float] = None,
    fixed_fee: Optional[float] = None,
    contingency_percentage: Optional[float] = None,
    retainer_amount: Optional[float] = None,
    date: Optional[str] = None,
) -> Dict[str, str]:
    """
    Generate a fee agreement document.

    Args:
        client_name: Client name
        lawyer_name: Attorney name
        firm_name: Firm name
        matter_description: Matter description
        fee_type: Type of fee arrangement
        hourly_rate: Hourly rate
        fixed_fee: Fixed fee amount
        contingency_percentage: Contingency percentage
        retainer_amount: Retainer required
        date: Agreement date

    Returns:
        Dict with title and content
    """
    if date is None:
        date = datetime.now().strftime("%B %d, %Y")

    # Fee-specific terms
    if fee_type == "hourly":
        fee_terms = f"""
HOURLY FEE ARRANGEMENT

Client agrees to pay Attorney for legal services at the rate of ${hourly_rate:.2f} per hour for attorney time. Paralegal and legal assistant time, if applicable, will be billed at reduced rates.

Time will be billed in increments of one-tenth (1/10) of an hour (six minutes). Client will receive monthly itemized statements showing the date, description, time spent, and charges for each service performed.
"""
    elif fee_type == "fixed":
        fee_terms = f"""
FIXED FEE ARRANGEMENT

Client agrees to pay Attorney a fixed fee of ${fixed_fee:.2f} for the legal services described above.

This fixed fee covers the scope of work described in this agreement. Any work outside this scope, including but not limited to appeals, enforcement actions, or additional proceedings, will be billed separately.
"""
    elif fee_type == "contingency":
        fee_terms = f"""
CONTINGENCY FEE ARRANGEMENT

Client agrees that Attorney's fee shall be {contingency_percentage}% of any recovery obtained, whether by settlement, judgment, or otherwise.

In the event of no recovery, Client shall not be obligated to pay any attorney's fee. However, Client remains responsible for all costs and expenses incurred.

This contingency fee arrangement complies with the requirements of 22 NYCRR Part 1215.
"""
    else:
        fee_terms = "[FEE TERMS TO BE INSERTED]"

    retainer_section = ""
    if retainer_amount:
        retainer_section = f"""
RETAINER

Client agrees to pay an initial retainer of ${retainer_amount:.2f} upon execution of this agreement. This retainer will be deposited into Attorney's IOLA trust account and applied against fees and costs as incurred.
"""

    agreement = f"""FEE AGREEMENT

Date: {date}

PARTIES

Client: {client_name}
Attorney: {lawyer_name}, {firm_name}

MATTER

{matter_description}

{fee_terms}
{retainer_section}
COSTS AND EXPENSES

In addition to legal fees, Client agrees to reimburse Attorney for all costs and expenses incurred in connection with this matter, including but not limited to:
- Court filing fees and service of process
- Deposition and transcript costs
- Expert witness fees
- Travel expenses
- Photocopying and postage
- Database and research charges

BILLING AND PAYMENT

Attorney will provide monthly statements. Payment is due within 30 days of receipt. Past due amounts may be subject to interest at the rate of 1% per month.

TERMINATION

Either party may terminate this agreement upon written notice. Upon termination, Client shall pay for all services rendered and costs incurred through the date of termination.

CLIENT ACKNOWLEDGMENT

Client acknowledges:
- Having read and understood this agreement
- Having received a copy of the Statement of Client's Rights
- That this agreement constitutes the entire fee arrangement
- The right to consult with another attorney before signing

SIGNATURES

____________________________     _____________
{client_name}                    Date
Client

____________________________     _____________
{lawyer_name}                    Date
Attorney
"""

    return {
        "title": f"Fee Agreement - {matter_description}",
        "content": agreement,
        "type": "fee_agreement",
    }


# =============================================================================
# STATUS UPDATE LETTER
# =============================================================================

def generate_status_update_letter(
    client_name: str,
    client_address: str,
    lawyer_name: str,
    firm_name: str,
    firm_address: str,
    matter_description: str,
    status_update: str,
    next_steps: str,
    date: Optional[str] = None,
) -> Dict[str, str]:
    """
    Generate a status update letter.

    Args:
        client_name: Client name
        client_address: Client address
        lawyer_name: Attorney name
        firm_name: Firm name
        firm_address: Firm address
        matter_description: Matter description
        status_update: Current status details
        next_steps: Upcoming steps
        date: Letter date

    Returns:
        Dict with title and content
    """
    if date is None:
        date = datetime.now().strftime("%B %d, %Y")

    letter = f"""{firm_name}
{firm_address}

{date}

{client_name}
{client_address}

Re: Status Update - {matter_description}

Dear {client_name}:

I am writing to provide you with an update on the status of your matter.

CURRENT STATUS
--------------
{status_update}

NEXT STEPS
----------
{next_steps}

Please do not hesitate to contact me if you have any questions or concerns. I will continue to keep you informed of any significant developments.

Very truly yours,


____________________________
{lawyer_name}
{firm_name}
"""

    return {
        "title": f"Status Update - {matter_description}",
        "content": letter,
        "type": "status_update",
    }


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def get_available_templates() -> List[Dict[str, str]]:
    """Get list of available document templates."""
    return [
        {
            "type": "engagement_letter",
            "name": "Engagement Letter",
            "description": "Initial client engagement letter with NY Part 1215 disclosures",
        },
        {
            "type": "closing_letter",
            "name": "Closing Letter",
            "description": "Letter confirming matter conclusion and file closure",
        },
        {
            "type": "fee_agreement",
            "name": "Fee Agreement",
            "description": "Detailed fee agreement document",
        },
        {
            "type": "status_update",
            "name": "Status Update Letter",
            "description": "Letter providing client with matter status update",
        },
    ]


# =============================================================================
# TESTING / DEBUG
# =============================================================================

if __name__ == "__main__":
    print("Document Templates Module")
    print("=========================")

    # Test engagement letter
    print("\n\nSample Engagement Letter:")
    print("-" * 50)
    letter = generate_engagement_letter(
        client_name="John Smith",
        client_address="123 Main Street\nNew York, NY 10001",
        lawyer_name="Jane Doe, Esq.",
        firm_name="Doe Law Office",
        firm_address="456 Legal Ave\nNew York, NY 10002",
        matter_description="Contract Review - Vendor Agreement",
        fee_arrangement="hourly",
        hourly_rate=350.00,
        retainer_amount=2500.00,
        scope_of_work="Review and negotiate vendor agreement for widget supply contract.",
    )
    print(letter["content"][:2000] + "...")
