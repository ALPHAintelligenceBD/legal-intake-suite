"""
test_health_calculator.py - Unit Tests for Health Score Calculator
===================================================================
Tests for client health score calculation and alerts.
"""

import pytest
import sys
import os
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestHealthScoreCalculation:
    """Tests for health score calculation logic."""

    def test_calculate_contact_days_score_recent(self):
        """Test contact days score for recent contact (0-7 days)."""
        from health_score_calculator import calculate_contact_days_score

        # Contact yesterday = high score
        score = calculate_contact_days_score(1)
        assert score == 100

    def test_calculate_contact_days_score_week(self):
        """Test contact days score for contact within a week."""
        from health_score_calculator import calculate_contact_days_score

        score = calculate_contact_days_score(7)
        assert score == 100

    def test_calculate_contact_days_score_two_weeks(self):
        """Test contact days score for contact 8-14 days ago."""
        from health_score_calculator import calculate_contact_days_score

        score = calculate_contact_days_score(10)
        assert score == 80

    def test_calculate_contact_days_score_month(self):
        """Test contact days score for contact 15-30 days ago."""
        from health_score_calculator import calculate_contact_days_score

        score = calculate_contact_days_score(20)
        assert score == 60

    def test_calculate_contact_days_score_old(self):
        """Test contact days score for contact 31-60 days ago."""
        from health_score_calculator import calculate_contact_days_score

        score = calculate_contact_days_score(45)
        assert score == 40

    def test_calculate_contact_days_score_very_old(self):
        """Test contact days score for contact 60+ days ago."""
        from health_score_calculator import calculate_contact_days_score

        score = calculate_contact_days_score(90)
        assert score == 20

    def test_calculate_contact_days_score_no_contact(self):
        """Test contact days score when no contact recorded."""
        from health_score_calculator import calculate_contact_days_score

        score = calculate_contact_days_score(None)
        assert score == 50  # Neutral if unknown

    def test_calculate_payment_promptness_on_time(self):
        """Test payment factor for on-time payments."""
        from health_score_calculator import calculate_payment_promptness_score

        # Pays on time, no overdue
        score = calculate_payment_promptness_score(
            avg_days_to_pay=0,
            has_overdue=False
        )
        assert score == 100

    def test_calculate_payment_promptness_early(self):
        """Test payment factor for early payments."""
        from health_score_calculator import calculate_payment_promptness_score

        # Pays early
        score = calculate_payment_promptness_score(
            avg_days_to_pay=-5,
            has_overdue=False
        )
        assert score == 100

    def test_calculate_payment_promptness_slightly_late(self):
        """Test payment factor for slightly late payments."""
        from health_score_calculator import calculate_payment_promptness_score

        score = calculate_payment_promptness_score(
            avg_days_to_pay=5,
            has_overdue=False
        )
        assert score == 80

    def test_calculate_payment_promptness_with_overdue(self):
        """Test payment factor with outstanding overdue invoices."""
        from health_score_calculator import calculate_payment_promptness_score

        # Has overdue invoices
        score = calculate_payment_promptness_score(
            avg_days_to_pay=0,
            has_overdue=True
        )
        assert score == 20  # Should be heavily penalized

    def test_calculate_payment_promptness_no_history(self):
        """Test payment factor when no payment history."""
        from health_score_calculator import calculate_payment_promptness_score

        score = calculate_payment_promptness_score(
            avg_days_to_pay=None,
            has_overdue=False
        )
        assert score == 70  # Neutral

    def test_calculate_outstanding_balance_no_balance(self):
        """Test outstanding balance score with zero balance."""
        from health_score_calculator import calculate_outstanding_balance_score

        score = calculate_outstanding_balance_score(0.0)
        assert score == 100

    def test_calculate_outstanding_balance_small(self):
        """Test outstanding balance score with small balance."""
        from health_score_calculator import calculate_outstanding_balance_score

        score = calculate_outstanding_balance_score(250.00)
        assert score == 80

    def test_calculate_outstanding_balance_medium(self):
        """Test outstanding balance score with medium balance."""
        from health_score_calculator import calculate_outstanding_balance_score

        score = calculate_outstanding_balance_score(1000.00)
        assert score == 60

    def test_calculate_outstanding_balance_large(self):
        """Test outstanding balance score with large balance."""
        from health_score_calculator import calculate_outstanding_balance_score

        score = calculate_outstanding_balance_score(3000.00)
        assert score == 40

    def test_calculate_engagement_score_active_client(self):
        """Test engagement score for active client."""
        from health_score_calculator import calculate_engagement_score

        score = calculate_engagement_score(
            has_active_matters=True,
            follow_ups_completed_ratio=1.0,
            recent_response=True
        )
        assert score == 100  # All factors positive

    def test_calculate_engagement_score_inactive_client(self):
        """Test engagement score for inactive client."""
        from health_score_calculator import calculate_engagement_score

        score = calculate_engagement_score(
            has_active_matters=False,
            follow_ups_completed_ratio=0.0,
            recent_response=False
        )
        assert score == 0  # No engagement

    def test_calculate_engagement_score_partial(self):
        """Test engagement score for partially engaged client."""
        from health_score_calculator import calculate_engagement_score

        score = calculate_engagement_score(
            has_active_matters=True,
            follow_ups_completed_ratio=0.5,
            recent_response=False
        )
        assert 50 <= score <= 75  # Partial engagement

    def test_health_score_weighted_combination(self):
        """Test that final score correctly weights all factors."""
        from health_score_calculator import (
            calculate_contact_days_score,
            calculate_payment_promptness_score,
            calculate_outstanding_balance_score,
            calculate_engagement_score,
            WEIGHT_CONTACT_DAYS,
            WEIGHT_PAYMENT_PROMPT,
            WEIGHT_OUTSTANDING,
            WEIGHT_ENGAGEMENT,
        )

        # All perfect scores
        score = int(
            calculate_contact_days_score(1) * WEIGHT_CONTACT_DAYS +
            calculate_payment_promptness_score(-2, False) * WEIGHT_PAYMENT_PROMPT +
            calculate_outstanding_balance_score(0) * WEIGHT_OUTSTANDING +
            calculate_engagement_score(True, 1.0, True) * WEIGHT_ENGAGEMENT
        )
        assert score == 100

        # Mixed scores - verify weighting
        # Weights: contact=30%, payment=25%, outstanding=15%, engagement=30%
        score = int(
            100 * WEIGHT_CONTACT_DAYS +  # 30 points
            100 * WEIGHT_PAYMENT_PROMPT +  # 25 points
            0 * WEIGHT_OUTSTANDING +  # 0 points
            0 * WEIGHT_ENGAGEMENT   # 0 points
        )
        assert 50 <= score <= 60  # Should be around 55


class TestHealthScoreAlerts:
    """Tests for health score alert generation."""

    def test_get_health_alerts_below_threshold(self):
        """Test getting alerts for clients below threshold."""
        from health_score_calculator import get_health_alerts

        # This would require mocked database
        # Testing the function signature and return structure
        with patch("health_score_calculator.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = [
                {
                    "client_id": "test-id",
                    "client_name": "Test Client",
                    "email": "test@example.com",
                    "phone": "555-1234",
                    "health_score": 35,
                    "factor_contact_days": 20,
                    "factor_payment_prompt": 40,
                    "factor_outstanding": 60,
                    "factor_engagement": 20,
                    "calculated_at": datetime.now(timezone.utc).isoformat(),
                }
            ]
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            alerts = get_health_alerts(user_id=1)

            assert len(alerts) == 1
            assert alerts[0]["health_score"] == 35
            assert alerts[0]["health_score"] < 50

    def test_identify_primary_concern(self):
        """Test identifying the primary concern from factor scores."""
        # Helper function to identify lowest factor
        def identify_primary_concern(contact, payment, outstanding, engagement):
            factors = {
                "contact": contact,
                "payment": payment,
                "outstanding": outstanding,
                "engagement": engagement,
            }
            lowest = min(factors, key=factors.get)
            return f"Low {lowest} score"

        # Contact is the lowest
        concern = identify_primary_concern(20, 80, 90, 70)
        assert "contact" in concern.lower()

        # Payment is the lowest
        concern = identify_primary_concern(80, 20, 90, 70)
        assert "payment" in concern.lower()


class TestHealthScoreSkipping:
    """Tests for health score calculation skipping logic."""

    def test_skip_new_client_without_invoices(self):
        """Test that new clients without invoices are skipped."""
        from health_score_calculator import calculate_client_health_score

        with patch("health_score_calculator.get_client_payment_data") as mock_payment:
            mock_payment.return_value = {"has_invoices": False}

            result = calculate_client_health_score("client-123", 1)

            # Should return None for clients without invoices
            assert result is None

    def test_calculate_for_client_with_invoices(self):
        """Test that clients with invoices get scores calculated."""
        from health_score_calculator import calculate_client_health_score

        with patch("health_score_calculator.get_client_payment_data") as mock_payment:
            with patch("health_score_calculator.get_client_contact_data") as mock_contact:
                with patch("health_score_calculator.get_client_engagement_data") as mock_engage:
                    mock_payment.return_value = {
                        "has_invoices": True,
                        "outstanding_amount": 0,
                        "has_overdue": False,
                        "avg_days_to_pay": 0,
                    }
                    mock_contact.return_value = {
                        "days_since_contact": 5,
                        "followup_completion_ratio": 1.0,
                    }
                    mock_engage.return_value = {
                        "has_active_matters": True,
                        "recent_response": True,
                    }

                    result = calculate_client_health_score("client-123", 1)

                    assert result is not None
                    assert "health_score" in result


class TestDormantClientDetection:
    """Tests for dormant client detection."""

    def test_identify_dormant_clients(self):
        """Test identification of dormant clients."""
        from health_score_calculator import get_dormant_clients

        with patch("health_score_calculator.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = [
                {
                    "client_id": "dormant-1",
                    "client_name": "Dormant Client",
                    "last_contact": (datetime.now(timezone.utc) - timedelta(days=100)).isoformat(),
                    "last_invoice": (datetime.now(timezone.utc) - timedelta(days=120)).isoformat(),
                }
            ]
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            dormant = get_dormant_clients(user_id=1, days_threshold=90)

            assert len(dormant) == 1
            assert dormant[0]["client_name"] == "Dormant Client"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
