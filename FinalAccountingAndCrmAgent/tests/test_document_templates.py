"""
test_document_templates.py - Unit Tests for Document Templates
===============================================================
Tests for legal document generation (engagement letters, closing letters, etc.).
"""

import pytest
import sys
import os
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestEngagementLetter:
    """Tests for engagement letter generation."""

    def test_generate_engagement_letter_hourly(self):
        """Test engagement letter with hourly fee arrangement."""
        from document_templates import generate_engagement_letter

        result = generate_engagement_letter(
            client_name="John Smith",
            client_address="123 Main St\nNew York, NY 10001",
            lawyer_name="Jane Doe, Esq.",
            firm_name="Doe Law Office",
            firm_address="456 Legal Ave\nNew York, NY 10002",
            matter_description="Contract Review",
            fee_arrangement="hourly",
            hourly_rate=350.00,
            retainer_amount=2500.00,
        )

        assert result["type"] == "engagement_letter"
        assert "John Smith" in result["content"]
        assert "$350.00" in result["content"]
        assert "$2,500.00" in result["content"] or "$2500.00" in result["content"]
        assert "STATEMENT OF CLIENT'S RIGHTS" in result["content"]
        assert "22 NYCRR Part 1215" in result["content"]

    def test_generate_engagement_letter_fixed(self):
        """Test engagement letter with fixed fee arrangement."""
        from document_templates import generate_engagement_letter

        result = generate_engagement_letter(
            client_name="ABC Corporation",
            client_address="789 Business Rd\nNew York, NY 10003",
            lawyer_name="Jane Doe, Esq.",
            firm_name="Doe Law Office",
            firm_address="456 Legal Ave\nNew York, NY 10002",
            matter_description="Business Formation",
            fee_arrangement="fixed",
            fixed_fee=5000.00,
        )

        assert "fixed fee" in result["content"].lower()
        assert "$5,000.00" in result["content"] or "$5000.00" in result["content"]

    def test_engagement_letter_includes_ny_disclosures(self):
        """Test that engagement letter includes NY Part 1215 disclosures."""
        from document_templates import generate_engagement_letter

        result = generate_engagement_letter(
            client_name="Test Client",
            client_address="Address",
            lawyer_name="Lawyer",
            firm_name="Firm",
            firm_address="Firm Address",
            matter_description="Matter",
            fee_arrangement="hourly",
            hourly_rate=300.00,
        )

        # Check for key elements of NY Part 1215
        assert "treated with courtesy" in result["content"]
        assert "independent professional judgment" in result["content"]
        assert "reasonable fee" in result["content"]
        assert "privacy" in result["content"]

    def test_engagement_letter_with_scope(self):
        """Test engagement letter with detailed scope of work."""
        from document_templates import generate_engagement_letter

        scope = "Review and negotiate the vendor agreement for widget supply contract."

        result = generate_engagement_letter(
            client_name="Test Client",
            client_address="Address",
            lawyer_name="Lawyer",
            firm_name="Firm",
            firm_address="Firm Address",
            matter_description="Vendor Agreement Review",
            fee_arrangement="hourly",
            hourly_rate=350.00,
            scope_of_work=scope,
        )

        assert scope in result["content"]


class TestClosingLetter:
    """Tests for closing letter generation."""

    def test_generate_closing_letter(self):
        """Test basic closing letter generation."""
        from document_templates import generate_closing_letter

        result = generate_closing_letter(
            client_name="John Smith",
            client_address="123 Main St\nNew York, NY 10001",
            lawyer_name="Jane Doe, Esq.",
            firm_name="Doe Law Office",
            firm_address="456 Legal Ave\nNew York, NY 10002",
            matter_description="Smith v. Jones Litigation",
            outcome_summary="Case settled favorably with payment of $50,000 to client.",
        )

        assert result["type"] == "closing_letter"
        assert "John Smith" in result["content"]
        assert "concluded" in result["content"].lower()
        assert "settled favorably" in result["content"]

    def test_closing_letter_file_retention(self):
        """Test closing letter includes file retention notice."""
        from document_templates import generate_closing_letter

        result = generate_closing_letter(
            client_name="Test Client",
            client_address="Address",
            lawyer_name="Lawyer",
            firm_name="Firm",
            firm_address="Firm Address",
            matter_description="Matter",
            outcome_summary="Summary",
            file_retention_years=10,
        )

        assert "10 years" in result["content"]
        assert "retention" in result["content"].lower() or "retain" in result["content"].lower()

    def test_closing_letter_original_documents(self):
        """Test closing letter mentions original documents."""
        from document_templates import generate_closing_letter

        result = generate_closing_letter(
            client_name="Test Client",
            client_address="Address",
            lawyer_name="Lawyer",
            firm_name="Firm",
            firm_address="Firm Address",
            matter_description="Matter",
            outcome_summary="Summary",
        )

        assert "original documents" in result["content"].lower()


class TestFeeAgreement:
    """Tests for fee agreement generation."""

    def test_generate_fee_agreement_hourly(self):
        """Test fee agreement with hourly arrangement."""
        from document_templates import generate_fee_agreement

        result = generate_fee_agreement(
            client_name="John Smith",
            lawyer_name="Jane Doe, Esq.",
            firm_name="Doe Law Office",
            matter_description="Employment Litigation",
            fee_type="hourly",
            hourly_rate=400.00,
            retainer_amount=5000.00,
        )

        assert result["type"] == "fee_agreement"
        assert "$400.00" in result["content"]
        assert "$5,000.00" in result["content"] or "$5000.00" in result["content"]
        assert "HOURLY FEE" in result["content"]

    def test_generate_fee_agreement_fixed(self):
        """Test fee agreement with fixed fee."""
        from document_templates import generate_fee_agreement

        result = generate_fee_agreement(
            client_name="ABC Corp",
            lawyer_name="Lawyer",
            firm_name="Firm",
            matter_description="Contract Drafting",
            fee_type="fixed",
            fixed_fee=2500.00,
        )

        assert "FIXED FEE" in result["content"]
        assert "$2,500.00" in result["content"] or "$2500.00" in result["content"]

    def test_generate_fee_agreement_contingency(self):
        """Test fee agreement with contingency arrangement."""
        from document_templates import generate_fee_agreement

        result = generate_fee_agreement(
            client_name="Plaintiff",
            lawyer_name="Lawyer",
            firm_name="Firm",
            matter_description="Personal Injury Case",
            fee_type="contingency",
            contingency_percentage=33.33,
        )

        assert "CONTINGENCY FEE" in result["content"]
        assert "33.33%" in result["content"]
        assert "no recovery" in result["content"].lower()

    def test_fee_agreement_costs_section(self):
        """Test fee agreement includes costs and expenses section."""
        from document_templates import generate_fee_agreement

        result = generate_fee_agreement(
            client_name="Client",
            lawyer_name="Lawyer",
            firm_name="Firm",
            matter_description="Matter",
            fee_type="hourly",
            hourly_rate=300.00,
        )

        assert "COSTS AND EXPENSES" in result["content"]
        assert "filing fees" in result["content"].lower()


class TestStatusUpdateLetter:
    """Tests for status update letter generation."""

    def test_generate_status_update_letter(self):
        """Test basic status update letter."""
        from document_templates import generate_status_update_letter

        result = generate_status_update_letter(
            client_name="John Smith",
            client_address="123 Main St\nNew York, NY 10001",
            lawyer_name="Jane Doe, Esq.",
            firm_name="Doe Law Office",
            firm_address="456 Legal Ave\nNew York, NY 10002",
            matter_description="Smith v. Jones",
            status_update="Discovery phase has been completed. We received all requested documents from opposing counsel.",
            next_steps="1. Review documents\n2. Prepare for depositions\n3. Schedule motion hearing",
        )

        assert result["type"] == "status_update"
        assert "CURRENT STATUS" in result["content"]
        assert "NEXT STEPS" in result["content"]
        assert "Discovery" in result["content"]

    def test_status_update_includes_contact_info(self):
        """Test status update encourages client contact."""
        from document_templates import generate_status_update_letter

        result = generate_status_update_letter(
            client_name="Client",
            client_address="Address",
            lawyer_name="Lawyer",
            firm_name="Firm",
            firm_address="Firm Address",
            matter_description="Matter",
            status_update="Status",
            next_steps="Next steps",
        )

        assert "contact" in result["content"].lower()
        assert "questions" in result["content"].lower()


class TestDocumentUtilities:
    """Tests for document template utilities."""

    def test_get_available_templates(self):
        """Test listing available document templates."""
        from document_templates import get_available_templates

        templates = get_available_templates()

        assert len(templates) >= 4  # At least 4 templates

        template_types = [t["type"] for t in templates]
        assert "engagement_letter" in template_types
        assert "closing_letter" in template_types
        assert "fee_agreement" in template_types
        assert "status_update" in template_types

    def test_document_includes_date(self):
        """Test that documents include the date."""
        from document_templates import generate_engagement_letter

        result = generate_engagement_letter(
            client_name="Client",
            client_address="Address",
            lawyer_name="Lawyer",
            firm_name="Firm",
            firm_address="Firm Address",
            matter_description="Matter",
            fee_arrangement="hourly",
            hourly_rate=300.00,
        )

        # Should include current date
        current_year = datetime.now().strftime("%Y")
        assert current_year in result["content"]

    def test_document_custom_date(self):
        """Test that documents can use custom date."""
        from document_templates import generate_engagement_letter

        custom_date = "January 15, 2024"

        result = generate_engagement_letter(
            client_name="Client",
            client_address="Address",
            lawyer_name="Lawyer",
            firm_name="Firm",
            firm_address="Firm Address",
            matter_description="Matter",
            fee_arrangement="hourly",
            hourly_rate=300.00,
            date=custom_date,
        )

        assert custom_date in result["content"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
