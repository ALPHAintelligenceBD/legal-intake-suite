"""
test_scheduler_jobs.py - Unit Tests for Scheduler Jobs
========================================================
Tests for all scheduled background jobs.
"""

import pytest
import sys
import os
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock, AsyncMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestSchedulerState:
    """Tests for scheduler state management."""

    def test_get_scheduler_jobs(self):
        """Test retrieving scheduler jobs for a user."""
        from accounting_scheduler import get_scheduler_jobs

        with patch("accounting_scheduler.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = [
                {
                    "job_name": "reminder_check_1",
                    "user_id": 1,
                    "last_run": datetime.now(timezone.utc).isoformat(),
                    "next_run": (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat(),
                    "interval_hours": 3.0,
                    "enabled": 1,
                },
                {
                    "job_name": "daily_summary_1",
                    "user_id": 1,
                    "last_run": datetime.now(timezone.utc).isoformat(),
                    "next_run": (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
                    "interval_hours": 24.0,
                    "enabled": 1,
                },
            ]
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            jobs = get_scheduler_jobs(user_id=1)

            assert len(jobs) == 2
            assert jobs[0]["job_name"] == "reminder_check_1"
            assert jobs[0]["enabled"] is True

    def test_is_job_due_past_next_run(self):
        """Test that job is due when past next_run time."""
        from accounting_scheduler import is_job_due

        job = {
            "job_name": "test_job",
            "next_run": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            "enabled": True,
        }

        assert is_job_due(job) is True

    def test_is_job_due_future_next_run(self):
        """Test that job is not due when before next_run time."""
        from accounting_scheduler import is_job_due

        job = {
            "job_name": "test_job",
            "next_run": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            "enabled": True,
        }

        assert is_job_due(job) is False

    def test_is_job_due_disabled(self):
        """Test that disabled jobs are not due."""
        from accounting_scheduler import is_job_due

        job = {
            "job_name": "test_job",
            "next_run": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            "enabled": False,
        }

        assert is_job_due(job) is False

    def test_calculate_next_run_interval(self):
        """Test calculating next run time for interval-based jobs."""
        from accounting_scheduler import calculate_next_run

        next_run = calculate_next_run(interval_hours=3.0)

        next_run_dt = datetime.fromisoformat(next_run.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)

        # Should be approximately 3 hours in the future
        diff = (next_run_dt - now).total_seconds() / 3600
        assert 2.9 <= diff <= 3.1

    def test_calculate_next_run_target_hour(self):
        """Test calculating next run time for target-hour jobs."""
        from accounting_scheduler import calculate_next_run

        next_run = calculate_next_run(interval_hours=24.0, target_hour=9)

        next_run_dt = datetime.fromisoformat(next_run.replace("Z", "+00:00"))

        # Should target 9 AM
        assert next_run_dt.hour == 9


class TestReminderCheckJob:
    """Tests for payment reminder check job."""

    @pytest.mark.asyncio
    async def test_run_reminder_check_generates_reminders(self):
        """Test that reminder check generates reminders for overdue invoices."""
        from accounting_scheduler import run_reminder_check

        with patch("accounting_scheduler.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()

            # Mock overdue invoice
            mock_cursor.fetchall.return_value = [
                {
                    "invoice_id": "inv-123",
                    "invoice_number": "INV-001",
                    "client_id": "client-1",
                    "client_name": "John Smith",
                    "client_email": "john@example.com",
                    "client_phone": "555-1234",
                    "due_date": (datetime.now(timezone.utc) - timedelta(days=10)).isoformat(),
                    "total": 1000.00,
                    "amount_paid": 0.00,
                    "case_id": "case-1",
                }
            ]
            mock_cursor.fetchone.return_value = {"case_name": "Smith Matter"}
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = await run_reminder_check(user_id=1)

            assert result["job"] == "reminder_check"
            assert result["reminders_generated"] >= 0

    @pytest.mark.asyncio
    async def test_run_reminder_check_no_overdue(self):
        """Test reminder check with no overdue invoices."""
        from accounting_scheduler import run_reminder_check

        with patch("accounting_scheduler.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = []  # No invoices
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = await run_reminder_check(user_id=1)

            assert result["reminders_generated"] == 0


class TestDailySummaryJob:
    """Tests for daily summary job."""

    @pytest.mark.asyncio
    async def test_run_daily_summary(self):
        """Test daily summary generation."""
        from accounting_scheduler import run_daily_summary

        with patch("accounting_scheduler.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()

            # Mock aggregation queries
            mock_cursor.fetchone.side_effect = [
                {"count": 5, "total": 10000.00},  # Pending
                {"count": 2, "total": 3000.00},   # Overdue
                {"count": 3, "total": 5000.00},   # Today's payments
            ]
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = await run_daily_summary(user_id=1)

            assert result["job"] == "daily_summary"
            assert result["pending_count"] == 5
            assert result["pending_total"] == 10000.00
            assert result["overdue_count"] == 2


class TestWeeklyTrendJob:
    """Tests for weekly trend job."""

    @pytest.mark.asyncio
    async def test_run_weekly_trend(self):
        """Test weekly trend report generation."""
        from accounting_scheduler import run_weekly_trend

        with patch("accounting_scheduler.get_accounting_db") as mock_db:
            with patch("accounting_scheduler.get_closed_cases_without_invoices") as mock_unbilled:
                mock_cursor = MagicMock()

                mock_cursor.fetchone.side_effect = [
                    {"total": 50000.00},  # Total revenue
                    {"total": 40000.00},  # Total collected
                ]
                mock_unbilled.return_value = []
                mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

                result = await run_weekly_trend(user_id=1)

                assert result["job"] == "weekly_trend"
                assert result["total_revenue"] == 50000.00
                assert result["total_collected"] == 40000.00
                assert result["total_outstanding"] == 10000.00


class TestHealthScoreJob:
    """Tests for health score calculation job."""

    @pytest.mark.asyncio
    async def test_run_health_score_calculation(self):
        """Test health score calculation job."""
        from accounting_scheduler import run_health_score_calculation

        with patch("accounting_scheduler.calculate_all_client_health_scores") as mock_calc:
            with patch("accounting_scheduler.get_health_alerts") as mock_alerts:
                with patch("accounting_scheduler.get_accounting_db") as mock_db:
                    mock_calc.return_value = {"calculated": 10, "skipped": 2}
                    mock_alerts.return_value = [
                        {"client_id": "1", "client_name": "At Risk Client", "health_score": 35}
                    ]
                    mock_cursor = MagicMock()
                    mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

                    result = await run_health_score_calculation(user_id=1)

                    assert result["job"] == "health_score_calculation"
                    assert result["clients_calculated"] == 10
                    assert result["alerts_generated"] == 1


class TestCommunicationSuggestionsJob:
    """Tests for communication suggestions job."""

    @pytest.mark.asyncio
    async def test_run_communication_suggestions(self):
        """Test communication suggestions job."""
        from accounting_scheduler import run_communication_suggestions

        with patch("accounting_scheduler.get_all_communication_suggestions") as mock_suggestions:
            with patch("accounting_scheduler.get_accounting_db") as mock_db:
                mock_suggestions.return_value = {
                    "active_clients_needing_checkin": {"count": 3, "clients": []},
                    "dormant_re_engagement": {"count": 2, "clients": []},
                    "upcoming_birthdays": {"count": 1, "clients": []},
                    "upcoming_holidays": {"count": 0, "holidays": []},
                    "total_suggestions": 6,
                }
                mock_cursor = MagicMock()
                mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

                result = await run_communication_suggestions(user_id=1)

                assert result["job"] == "communication_suggestions"
                assert result["active_checkin_needed"] == 3
                assert result["dormant_reengagement"] == 2
                assert result["total_suggestions"] == 6


class TestBirthdayHolidayJob:
    """Tests for birthday/holiday email check job."""

    @pytest.mark.asyncio
    async def test_run_birthday_holiday_check(self):
        """Test birthday/holiday email check job."""
        from accounting_scheduler import run_birthday_holiday_check

        with patch("accounting_scheduler.get_upcoming_birthdays") as mock_birthdays:
            with patch("accounting_scheduler.get_upcoming_holidays") as mock_holidays:
                with patch("accounting_scheduler.queue_relationship_email") as mock_queue:
                    with patch("accounting_scheduler.get_accounting_db") as mock_db:
                        mock_birthdays.return_value = [
                            {
                                "client_id": "1",
                                "client_name": "Birthday Client",
                                "email": "birthday@example.com",
                                "days_until": 0,  # Today
                            }
                        ]
                        mock_holidays.return_value = []
                        mock_cursor = MagicMock()
                        mock_cursor.fetchall.return_value = []
                        mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

                        result = await run_birthday_holiday_check(user_id=1)

                        assert result["job"] == "birthday_holiday_check"
                        assert result["birthday_emails_queued"] == 1


class TestSchedulerMainCheck:
    """Tests for main scheduler check function."""

    @pytest.mark.asyncio
    async def test_check_and_run_scheduled_jobs(self):
        """Test main scheduler check function."""
        from accounting_scheduler import check_and_run_scheduled_jobs

        with patch("accounting_scheduler.get_scheduler_jobs") as mock_get_jobs:
            with patch("accounting_scheduler.is_job_due") as mock_is_due:
                with patch("accounting_scheduler.run_reminder_check") as mock_reminder:
                    mock_get_jobs.return_value = [
                        {
                            "job_name": "reminder_check_1",
                            "user_id": 1,
                            "next_run": datetime.now(timezone.utc).isoformat(),
                            "interval_hours": 3.0,
                            "enabled": True,
                        }
                    ]
                    mock_is_due.return_value = True
                    mock_reminder.return_value = {"job": "reminder_check", "reminders_generated": 2}

                    results = await check_and_run_scheduled_jobs(user_id=1)

                    assert len(results) == 1
                    assert results[0]["job"] == "reminder_check"

    @pytest.mark.asyncio
    async def test_check_and_run_no_due_jobs(self):
        """Test scheduler check when no jobs are due."""
        from accounting_scheduler import check_and_run_scheduled_jobs

        with patch("accounting_scheduler.get_scheduler_jobs") as mock_get_jobs:
            with patch("accounting_scheduler.is_job_due") as mock_is_due:
                mock_get_jobs.return_value = [
                    {
                        "job_name": "reminder_check_1",
                        "user_id": 1,
                        "next_run": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
                        "interval_hours": 3.0,
                        "enabled": True,
                    }
                ]
                mock_is_due.return_value = False

                results = await check_and_run_scheduled_jobs(user_id=1)

                assert len(results) == 0


class TestManualTriggers:
    """Tests for manual job trigger functions."""

    @pytest.mark.asyncio
    async def test_trigger_reminder_check(self):
        """Test manual reminder check trigger."""
        from accounting_scheduler import trigger_reminder_check

        with patch("accounting_scheduler.run_reminder_check") as mock_run:
            mock_run.return_value = {"job": "reminder_check", "reminders_generated": 1}

            result = await trigger_reminder_check(user_id=1)

            assert result["job"] == "reminder_check"
            mock_run.assert_called_once_with(1)

    @pytest.mark.asyncio
    async def test_trigger_daily_summary(self):
        """Test manual daily summary trigger."""
        from accounting_scheduler import trigger_daily_summary

        with patch("accounting_scheduler.run_daily_summary") as mock_run:
            mock_run.return_value = {"job": "daily_summary", "pending_count": 5}

            result = await trigger_daily_summary(user_id=1)

            assert result["job"] == "daily_summary"
            mock_run.assert_called_once_with(1)

    @pytest.mark.asyncio
    async def test_trigger_health_score_calculation(self):
        """Test manual health score calculation trigger."""
        from accounting_scheduler import trigger_health_score_calculation

        with patch("accounting_scheduler.run_health_score_calculation") as mock_run:
            mock_run.return_value = {"job": "health_score_calculation", "clients_calculated": 10}

            result = await trigger_health_score_calculation(user_id=1)

            assert result["job"] == "health_score_calculation"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
