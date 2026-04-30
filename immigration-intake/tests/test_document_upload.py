"""
test_document_upload.py - Document Upload Tests
===================================================
Validation, storage, type guessing.
"""

import os
import pytest
from app.documents.upload import validate_upload, store_document, UploadError
from app.documents.extractor import extract_document_metadata, _guess_type_from_filename


class TestValidation:

    def test_valid_pdf(self):
        ext, name = validate_upload("test.pdf", 1000)
        assert ext == "pdf"

    def test_valid_jpg(self):
        ext, name = validate_upload("photo.jpg", 500)
        assert ext == "jpg"

    def test_valid_docx(self):
        ext, name = validate_upload("document.docx", 2000)
        assert ext == "docx"

    def test_invalid_extension(self):
        with pytest.raises(UploadError, match="not allowed"):
            validate_upload("test.exe", 1000)

    def test_no_extension(self):
        with pytest.raises(UploadError, match="no extension"):
            validate_upload("testfile", 1000)

    def test_empty_filename(self):
        with pytest.raises(UploadError, match="No filename"):
            validate_upload("", 1000)

    def test_too_large(self):
        with pytest.raises(UploadError, match="too large"):
            validate_upload("test.pdf", 20_000_000)

    def test_empty_file(self):
        with pytest.raises(UploadError, match="empty"):
            validate_upload("test.pdf", 0)

    def test_sanitized_filename(self):
        ext, name = validate_upload("my file (1).pdf", 1000)
        assert " " not in name
        assert "(" not in name


class TestDocumentStorage:

    def test_store_document(self, db_path, lead_id):
        content = b"fake pdf content"
        doc = store_document(lead_id, "test.pdf", content, db_path)
        assert doc["external_id"].startswith("doc_")
        assert doc["file_type"] == "pdf"
        assert doc["file_size_bytes"] == len(content)
        assert os.path.exists(doc["stored_path"])

    def test_store_creates_upload_dir(self, db_path, lead_id, tmp_path):
        from app.config import settings
        new_dir = str(tmp_path / "new_uploads")
        settings.upload_dir = new_dir
        content = b"test content"
        doc = store_document(lead_id, "test.pdf", content, db_path)
        assert os.path.exists(new_dir)


class TestTypeGuessing:

    def test_passport(self):
        assert _guess_type_from_filename("passport_scan.pdf") == "passport"

    def test_visa(self):
        assert _guess_type_from_filename("visa_copy.jpg") == "visa"

    def test_i94(self):
        assert _guess_type_from_filename("i-94.pdf") == "visa"

    def test_green_card(self):
        assert _guess_type_from_filename("green_card_front.jpg") == "green_card"

    def test_marriage_certificate(self):
        assert _guess_type_from_filename("marriage_certificate.pdf") == "marriage_certificate"

    def test_birth_certificate(self):
        assert _guess_type_from_filename("birth_certificate.pdf") == "birth_certificate"

    def test_i797(self):
        assert _guess_type_from_filename("i-797_receipt.pdf") == "petition_receipt_i797"

    def test_nta(self):
        assert _guess_type_from_filename("notice_to_appear.pdf") == "court_notice_nta"

    def test_tax_return(self):
        assert _guess_type_from_filename("tax_return_2025.pdf") == "tax_return"

    def test_ead(self):
        assert _guess_type_from_filename("ead_card.jpg") == "ead"

    def test_unknown(self):
        assert _guess_type_from_filename("random_file.pdf") == "other"
