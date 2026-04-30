"""
test_document_upload.py - Document Upload Tests
==================================================
Tests file validation, storage, and metadata extraction.

Author: Privacce Labs
"""

import os
import pytest
from datetime import datetime, timezone
from app.documents.upload import validate_upload, store_document, UploadError
from app.documents.extractor import extract_document_metadata, _guess_type_from_filename
from app.db.connection import get_db
from tests.conftest import TEST_FIRM_ID


def _create_test_lead(db_path, firm_id=TEST_FIRM_ID):
    """Helper: create a lead and return its ID."""
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        cursor = conn.execute("""
            INSERT INTO leads (
                firm_id, external_id, case_type, template_id,
                status, phase, created_at, updated_at
            ) VALUES (?, ?, 'auto_accident', 'auto_accident',
                      'chat_phase', 'chat', ?, ?)
        """, (firm_id, f"lead_doc_{now}", now, now))
        return cursor.lastrowid


class TestValidateUpload:

    def test_valid_pdf(self):
        ext, name = validate_upload("report.pdf", 1000)
        assert ext == "pdf"

    def test_valid_jpg(self):
        ext, name = validate_upload("photo.jpg", 500)
        assert ext == "jpg"

    def test_valid_png(self):
        ext, name = validate_upload("image.png", 500)
        assert ext == "png"

    def test_rejects_invalid_type(self):
        with pytest.raises(UploadError, match="not allowed"):
            validate_upload("virus.exe", 1000)

    def test_rejects_no_extension(self):
        with pytest.raises(UploadError, match="no extension"):
            validate_upload("noext", 1000)

    def test_rejects_oversized_file(self):
        with pytest.raises(UploadError, match="too large"):
            validate_upload("big.pdf", 20 * 1024 * 1024)  # 20MB

    def test_rejects_empty_file(self):
        with pytest.raises(UploadError, match="empty"):
            validate_upload("empty.pdf", 0)

    def test_rejects_no_filename(self):
        with pytest.raises(UploadError, match="No filename"):
            validate_upload("", 100)


class TestStoreDocument:

    def test_stores_file_and_returns_metadata(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        content = b"fake pdf content"
        result = store_document(lead_id, "test.pdf", content, db_path=fresh_db)
        assert result["original_filename"] == "test.pdf"
        assert result["file_type"] == "pdf"
        assert result["file_size_bytes"] == len(content)
        assert result["external_id"].startswith("doc_")
        # Cleanup
        if os.path.exists(result["stored_path"]):
            os.unlink(result["stored_path"])

    def test_rejects_invalid_upload(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        with pytest.raises(UploadError):
            store_document(lead_id, "bad.exe", b"content", db_path=fresh_db)


class TestDocTypeGuess:

    def test_police_report_guess(self):
        assert _guess_type_from_filename("police_report.pdf") == "police_report"

    def test_medical_record_guess(self):
        assert _guess_type_from_filename("medical_records.pdf") == "medical_record"

    def test_insurance_guess(self):
        assert _guess_type_from_filename("insurance_card.jpg") == "insurance_doc"

    def test_photo_guess(self):
        assert _guess_type_from_filename("photo_scene.jpg") == "photo"

    def test_unknown_guess(self):
        assert _guess_type_from_filename("random.pdf") == "other"


class TestDocExtraction:

    def test_extraction_returns_metadata(self, fresh_db):
        lead_id = _create_test_lead(fresh_db)
        # First store a document
        content = b"fake content"
        doc = store_document(lead_id, "report.pdf", content, db_path=fresh_db)
        # Now extract metadata
        meta = extract_document_metadata(
            doc["id"], "report.pdf", "pdf", db_path=fresh_db,
        )
        assert "doc_type_guess" in meta
        assert "dates" in meta
        assert "names" in meta
        assert "summary" in meta
        # Cleanup
        if os.path.exists(doc["stored_path"]):
            os.unlink(doc["stored_path"])
