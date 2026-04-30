"""
test_voice_commands.py - Unit Tests for Voice Command System
=============================================================
Tests for voice intent parsing and command handling.
"""

import pytest
import sys
import os
import json
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock, AsyncMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestVoiceIntentParser:
    """Tests for voice intent parsing."""

    def test_parse_invoice_generation_intent(self):
        """Test parsing invoice generation command."""
        from voice_intent_parser import parse_intent_fallback

        text = "Generate an invoice for John Smith for the contract review"
        result = parse_intent_fallback(text)

        assert result["intent_type"] == "ACCOUNTING_GENERATE_INVOICE"
        assert "john smith" in result["entities"].get("client_name", "").lower()

    def test_parse_send_reminder_intent(self):
        """Test parsing send reminder command."""
        from voice_intent_parser import parse_intent_fallback

        text = "Send a payment reminder to ABC Corporation"
        result = parse_intent_fallback(text)

        assert result["intent_type"] == "ACCOUNTING_SEND_REMINDER"
        assert "abc corporation" in result["entities"].get("client_name", "").lower()

    def test_parse_mark_paid_intent(self):
        """Test parsing mark paid command."""
        from voice_intent_parser import parse_intent_fallback

        text = "Mark invoice 123 as paid"
        result = parse_intent_fallback(text)

        assert result["intent_type"] == "ACCOUNTING_MARK_PAID"
        assert "123" in str(result["entities"].get("invoice_number", ""))

    def test_parse_query_invoice_intent(self):
        """Test parsing invoice query command."""
        from voice_intent_parser import parse_intent_fallback

        text = "What invoices are outstanding for Smith"
        result = parse_intent_fallback(text)

        assert "QUERY" in result["intent_type"]

    def test_parse_create_client_intent(self):
        """Test parsing create client command."""
        from voice_intent_parser import parse_intent_fallback

        text = "Add a new client named Jane Doe"
        result = parse_intent_fallback(text)

        assert result["intent_type"] == "CRM_CREATE_CLIENT"
        assert "jane doe" in result["entities"].get("client_name", "").lower()

    def test_parse_schedule_followup_intent(self):
        """Test parsing schedule follow-up command."""
        from voice_intent_parser import parse_intent_fallback

        text = "Schedule a follow-up call with Johnson next week"
        result = parse_intent_fallback(text)

        assert result["intent_type"] == "CRM_SCHEDULE_FOLLOWUP"

    def test_parse_log_contact_intent(self):
        """Test parsing log contact command."""
        from voice_intent_parser import parse_intent_fallback

        text = "Log a phone call with Client ABC about the settlement"
        result = parse_intent_fallback(text)

        assert result["intent_type"] == "CRM_LOG_CONTACT"

    def test_parse_unknown_intent(self):
        """Test parsing unrecognized command."""
        from voice_intent_parser import parse_intent_fallback

        text = "What is the weather today?"
        result = parse_intent_fallback(text)

        assert result["intent_type"] == "UNKNOWN"
        assert result["confidence"] < 0.7

    def test_parse_ambiguous_client_name(self):
        """Test handling ambiguous client names."""
        from voice_intent_parser import parse_intent_fallback

        text = "Invoice for Smith"
        result = parse_intent_fallback(text)

        # Should flag as potentially ambiguous
        assert "smith" in result["entities"].get("client_name", "").lower()


class TestLLMIntentParsing:
    """Tests for LLM-based intent parsing."""

    @pytest.mark.asyncio
    async def test_llm_intent_parsing_success(self):
        """Test successful LLM intent parsing."""
        from voice_intent_parser import parse_intent_via_llm

        mock_response = {
            "response": json.dumps({
                "intent_type": "ACCOUNTING_GENERATE_INVOICE",
                "entities": {"client_name": "John Smith", "matter": "contract review"},
                "confidence": 0.95,
            })
        }

        with patch("httpx.AsyncClient") as mock_client:
            mock_post = AsyncMock(return_value=MagicMock(
                status_code=200,
                json=MagicMock(return_value=mock_response)
            ))
            mock_client.return_value.__aenter__.return_value.post = mock_post

            result = await parse_intent_via_llm("Generate invoice for John Smith")

            assert result["intent_type"] == "ACCOUNTING_GENERATE_INVOICE"
            assert result["confidence"] >= 0.9

    @pytest.mark.asyncio
    async def test_llm_intent_parsing_fallback_on_error(self):
        """Test fallback to pattern matching when LLM fails."""
        from voice_intent_parser import parse_intent_via_llm

        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__.return_value.post = AsyncMock(
                side_effect=Exception("Connection failed")
            )

            result = await parse_intent_via_llm("Generate invoice for John Smith")

            # Should still return a result via fallback
            assert result is not None
            assert "intent_type" in result


class TestConfidenceThreshold:
    """Tests for confidence threshold handling."""

    def test_high_confidence_no_confirmation(self):
        """Test that high confidence commands don't need confirmation."""
        from voice_intent_parser import needs_confirmation

        result = needs_confirmation(confidence=0.92, intent_type="ACCOUNTING_GENERATE_INVOICE")
        assert result is False

    def test_low_confidence_needs_confirmation(self):
        """Test that low confidence commands need confirmation."""
        from voice_intent_parser import needs_confirmation

        result = needs_confirmation(confidence=0.65, intent_type="ACCOUNTING_GENERATE_INVOICE")
        assert result is True

    def test_confidence_threshold_boundary(self):
        """Test behavior at the 70% threshold boundary."""
        from voice_intent_parser import needs_confirmation

        # At threshold - should not need confirmation
        result = needs_confirmation(confidence=0.70, intent_type="ACCOUNTING_GENERATE_INVOICE")
        assert result is False

        # Just below - should need confirmation
        result = needs_confirmation(confidence=0.69, intent_type="ACCOUNTING_GENERATE_INVOICE")
        assert result is True


class TestClientDisambiguation:
    """Tests for client name disambiguation."""

    def test_find_matching_clients(self):
        """Test finding clients matching a partial name."""
        from voice_intent_parser import find_matching_clients

        with patch("voice_intent_parser.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = [
                {"client_id": "1", "client_name": "John Smith"},
                {"client_id": "2", "client_name": "Jane Smith"},
                {"client_id": "3", "client_name": "Smith Corp"},
            ]
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            matches = find_matching_clients("Smith", user_id=1)

            assert len(matches) == 3

    def test_no_matching_clients(self):
        """Test when no clients match the name."""
        from voice_intent_parser import find_matching_clients

        with patch("voice_intent_parser.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = []
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            matches = find_matching_clients("NonexistentClient", user_id=1)

            assert len(matches) == 0

    def test_exact_match_single_client(self):
        """Test when exactly one client matches."""
        from voice_intent_parser import find_matching_clients

        with patch("voice_intent_parser.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchall.return_value = [
                {"client_id": "1", "client_name": "Unique Client Name"},
            ]
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            matches = find_matching_clients("Unique Client Name", user_id=1)

            assert len(matches) == 1


class TestVoiceCommandHandlers:
    """Tests for voice command intent handlers."""

    @pytest.mark.asyncio
    async def test_handle_generate_invoice(self):
        """Test invoice generation handler."""
        from voice_command_router import handle_generate_invoice

        with patch("voice_command_router.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = {
                "client_id": "client-123",
                "client_name": "John Smith",
                "email": "john@example.com",
            }
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = await handle_generate_invoice(
                user_id=1,
                entities={"client_name": "John Smith"},
            )

            assert result["status"] == "pending_approval"

    @pytest.mark.asyncio
    async def test_handle_send_reminder(self):
        """Test send reminder handler."""
        from voice_command_router import handle_send_reminder

        with patch("voice_command_router.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = {
                "invoice_id": "inv-123",
                "invoice_number": "INV-001",
                "client_name": "John Smith",
                "total": 1000.00,
                "amount_paid": 0.00,
            }
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = await handle_send_reminder(
                user_id=1,
                entities={"client_name": "John Smith"},
            )

            assert "queue_id" in result or "message" in result

    @pytest.mark.asyncio
    async def test_handle_log_contact(self):
        """Test contact logging handler."""
        from voice_command_router import handle_log_contact

        with patch("voice_command_router.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = {
                "client_id": "client-123",
                "client_name": "John Smith",
            }
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            result = await handle_log_contact(
                user_id=1,
                entities={
                    "client_name": "John Smith",
                    "contact_type": "phone_call",
                    "notes": "Discussed case status",
                },
            )

            # Contact logging doesn't need approval
            assert result["status"] == "completed"


class TestVoiceCommandLogging:
    """Tests for voice command audit logging."""

    def test_log_voice_command(self):
        """Test that voice commands are logged for audit."""
        from voice_command_router import log_voice_command

        with patch("voice_command_router.get_accounting_db") as mock_db:
            mock_cursor = MagicMock()
            mock_db.return_value.__enter__.return_value.cursor.return_value = mock_cursor

            log_voice_command(
                user_id=1,
                transcription="Generate invoice for Smith",
                intent_type="ACCOUNTING_GENERATE_INVOICE",
                entities={"client_name": "Smith"},
                confidence=0.92,
                action_taken="pending_approval",
            )

            assert mock_cursor.execute.called


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
