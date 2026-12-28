"""Tests for Phase 4 quotation document upload, extraction, validation, and security."""

from pathlib import Path
import shutil
from typing import Generator
import uuid

import fitz
from fastapi.testclient import TestClient
from openpyxl import Workbook
import pytest
from sqlalchemy.orm import Session

from app.auth.rbac import get_current_user
from app.core.config import get_settings
from app.database.session import get_db
from app.main import app
from app.models.users import User


@pytest.fixture()
def isolated_tmp_dir(
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
) -> Generator[Path, None, None]:
    """Direct uploads and staging JSONs to an isolated workspace temp directory."""
    base = Path(__file__).resolve().parents[1] / ".pytest_tmp" / str(uuid.uuid4())
    base.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    monkeypatch.setattr(settings, "quotation_upload_dir", str(base / "uploads"))
    monkeypatch.setattr(settings, "quotation_staging_dir", str(base / "staging"))
    monkeypatch.setattr(settings, "max_upload_size_bytes", 2 * 1024 * 1024)

    test_user = User(
        email=f"doc.tester.{uuid.uuid4().hex[:6]}@buildwise-synthetic.local",
        full_name="Doc Tester",
        role="procurement_manager",
        is_active=True,
    )
    db_session.add(test_user)
    db_session.flush()

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: test_user
    try:
        yield base
    finally:
        app.dependency_overrides.clear()
        shutil.rmtree(base, ignore_errors=True)


def _build_pdf_bytes(lines: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 50
    for line in lines:
        page.insert_text((40, y), line, fontsize=10)
        y += 16
    data = doc.tobytes()
    doc.close()
    return data


def _upload_and_extract(
    client: TestClient,
    filename: str,
    content: bytes,
    content_type: str,
) -> tuple[str, dict]:
    up_resp = client.post(
        "/api/v1/quotation-documents/upload",
        files={"file": (filename, content, content_type)},
    )
    assert up_resp.status_code == 201, up_resp.text
    doc_id = up_resp.json()["document_id"]

    ext_resp = client.post(f"/api/v1/quotation-documents/{doc_id}/extract")
    return doc_id, ext_resp.json()


def test_standard_pdf_extraction_and_validation(isolated_tmp_dir: Path) -> None:
    """Standard valid PDF quotation extracts all sections and passes validation."""
    client = TestClient(app)
    pdf_bytes = _build_pdf_bytes(
        [
            "Vendor Name: Sahyadri Aggregates & Cement #1",
            "Address: Pune, Maharashtra",
            "Contact Email: sales@synthetic-vendor.local",
            "Synthetic Tax ID: 27SYNTH00001Z1",
            "Quotation Number: QT-STD-001",
            "Quotation Date: 2026-06-01",
            "Valid Until: 2026-06-30",
            "Currency: INR",
            "Payment Terms: Net 30 days",
            "Delivery Terms: Ex-Site Pune",
            "Tax Mode: Exclusive",
            "ITEM | OPC 53 Cement | SahyadriCem | 50kg bag | OPC-53 | 100 | bag | 400.00 | 0 | 18 | 40000.00",
            "Freight: 2000.00",
            "Subtotal: 40000.00",
            "Tax Summary: 7200.00",
            "Grand Total: 49200.00",
        ]
    )

    doc_id, extracted = _upload_and_extract(client, "quote.pdf", pdf_bytes, "application/pdf")
    assert extracted["status"] == "validated"
    assert extracted["vendor"]["vendor_name"] == "Sahyadri Aggregates & Cement #1"
    assert extracted["header"]["quotation_number"] == "QT-STD-001"
    assert len(extracted["line_items"]) == 1
    assert extracted["charges"]["grand_total"] == "49200.00"

    get_resp = client.get(f"/api/v1/quotation-documents/{doc_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["document_id"] == doc_id

    val_resp = client.get(f"/api/v1/quotation-documents/{doc_id}/validation")
    assert val_resp.status_code == 200
    assert val_resp.json()["is_valid"] is True
    assert val_resp.json()["error_count"] == 0


def test_multi_item_pdf_extraction(isolated_tmp_dir: Path) -> None:
    """PDF with multiple line items extracts and validates all rows."""
    client = TestClient(app)
    pdf_bytes = _build_pdf_bytes(
        [
            "Vendor Name: Deccan Steel #2",
            "Quotation Number: QT-MUL-002",
            "Quotation Date: 2026-06-02",
            "Valid Until: 2026-07-02",
            "Currency: INR",
            "Tax Mode: Exclusive",
            "ITEM | TMT 12mm | WesternSteel | Rebar | Fe-550D | 10 | mt | 58000.00 | 5 | 18 | 551000.00",
            "ITEM | TMT 16mm | WesternSteel | Rebar | Fe-550D | 5 | mt | 60000.00 | 0 | 18 | 300000.00",
            "Freight: 5000.00",
            "Subtotal: 851000.00",
            "Tax Summary: 153180.00",
            "Grand Total: 1009180.00",
        ]
    )

    _, extracted = _upload_and_extract(client, "multi.pdf", pdf_bytes, "application/pdf")
    assert extracted["status"] == "validated"
    assert len(extracted["line_items"]) == 2
    assert extracted["line_items"][0]["discount_pct"] == "5"


def test_excel_quotation_extraction(isolated_tmp_dir: Path) -> None:
    """Excel .xlsx quotation extracts header, table items, and charges."""
    xlsx_path = isolated_tmp_dir / "quote.xlsx"
    wb = Workbook()
    ws = wb.active
    for row in [
        ("Vendor Name", "Kaveri Ceramics #3"),
        ("Quotation Number", "QT-XLS-003"),
        ("Quotation Date", "2026-06-03"),
        ("Valid Until", "2026-07-03"),
        ("Currency", "INR"),
        ("Tax Mode", "Exclusive"),
        ("Material", "Brand", "Specification", "Qty", "Unit", "Unit Price", "GST %", "Line Total"),
        ("Vitrified Tile", "Kaveri", "600x600mm", 100, "sqm", 700.00, 18, 70000.00),
        ("Freight", 2500.00),
        ("Subtotal", 70000.00),
        ("Tax Summary", 12600.00),
        ("Grand Total", 85100.00),
    ]:
        ws.append(list(row))
    wb.save(xlsx_path)
    wb.close()

    client = TestClient(app)
    _, extracted = _upload_and_extract(
        client,
        "../../path/traversal/quote.xlsx",
        xlsx_path.read_bytes(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    assert extracted["file_format"] == "xlsx"
    assert extracted["status"] == "validated"
    assert extracted["vendor"]["vendor_name"] == "Kaveri Ceramics #3"
    assert len(extracted["line_items"]) == 1
    assert "/" not in extracted["stored_filename"]
    assert "\\" not in extracted["stored_filename"]


def test_missing_fields_and_invalid_dates_flagged(isolated_tmp_dir: Path) -> None:
    """Missing fields and valid_until < quotation_date are flagged without inventing values."""
    client = TestClient(app)
    pdf_bytes = _build_pdf_bytes(
        [
            "Vendor Name: Konkan Roofing #4",
            "Quotation Number: QT-DATE-004",
            "Quotation Date: 2026-06-15",
            "Valid Until: 2026-06-01",
            "ITEM | Roofing Sheet | RoofSpan | Sheet | | 10 | sqm | 500.00 | 0 | 18 | 5000.00",
            "Subtotal: 5000.00",
            "Tax Summary: 900.00",
            "Grand Total: 5900.00",
        ]
    )

    doc_id, extracted = _upload_and_extract(client, "bad_dates.pdf", pdf_bytes, "application/pdf")
    assert extracted["status"] == "needs_review"
    assert "line_items[1].specification" in extracted["missing_fields"]
    codes = {issue["code"] for issue in extracted["validation_issues"]}
    assert "VALID_UNTIL_BEFORE_QUOTATION_DATE" in codes
    assert "AMBIGUOUS_TAX_MODE" in codes

    val_resp = client.get(f"/api/v1/quotation-documents/{doc_id}/validation").json()
    assert val_resp["is_valid"] is False
    assert val_resp["error_count"] >= 1


def test_invalid_quantities_and_financial_inconsistencies_flagged(isolated_tmp_dir: Path) -> None:
    """Non-positive quantities and mismatched totals are flagged, not silently fixed."""
    client = TestClient(app)
    pdf_bytes = _build_pdf_bytes(
        [
            "Vendor Name: Apex Trading #5",
            "Quotation Number: QT-ERR-005",
            "Quotation Date: 2026-06-06",
            "Valid Until: 2026-06-25",
            "Tax Mode: Exclusive",
            "ITEM | AAC Block | AeroBlock | Block | 600kg/m3 | 0 | cbm | 3800.00 | 0 | 12 | 19000.00",
            "Subtotal: 10000.00",
            "Tax Summary: 1200.00",
            "Grand Total: 99999.00",
        ]
    )

    _, extracted = _upload_and_extract(client, "bad_math.pdf", pdf_bytes, "application/pdf")
    assert extracted["status"] == "needs_review"
    # Original extracted grand_total must not be silently overwritten
    assert extracted["charges"]["grand_total"] == "99999.00"
    codes = {issue["code"] for issue in extracted["validation_issues"]}
    assert "INVALID_QUANTITY" in codes
    assert "SUBTOTAL_MISMATCH" in codes
    assert "GRAND_TOTAL_MISMATCH" in codes


def test_scanned_pdf_detection(isolated_tmp_dir: Path) -> None:
    """A PDF with a blank/image-only page and no text is flagged as scanned."""
    doc = fitz.open()
    doc.new_page()  # Blank page with 0 text characters
    pdf_bytes = doc.tobytes()
    doc.close()

    client = TestClient(app)
    _, extracted = _upload_and_extract(client, "scanned.pdf", pdf_bytes, "application/pdf")
    assert extracted["is_scanned_pdf"] is True
    assert extracted["status"] == "needs_review"


def test_security_rejects_unsupported_oversized_and_corrupted_files(isolated_tmp_dir: Path) -> None:
    """Unsupported extensions, oversized uploads, and corrupted payloads are rejected."""
    client = TestClient(app)

    # Unsupported file type
    resp_ext = client.post(
        "/api/v1/quotation-documents/upload",
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert resp_ext.status_code == 415

    # Oversized file (> 2 MB configured in fixture)
    oversized = b"%PDF-1.4\n" + (b"0" * (2 * 1024 * 1024 + 100))
    resp_big = client.post(
        "/api/v1/quotation-documents/upload",
        files={"file": ("huge.pdf", oversized, "application/pdf")},
    )
    assert resp_big.status_code == 413

    # Fake PDF magic bytes
    resp_magic = client.post(
        "/api/v1/quotation-documents/upload",
        files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
    )
    assert resp_magic.status_code == 400

    # Corrupted PDF (valid magic bytes, broken body)
    up_corrupt = client.post(
        "/api/v1/quotation-documents/upload",
        files={"file": ("corrupt.pdf", b"%PDF-1.4\ncorrupted-stream-data", "application/pdf")},
    )
    assert up_corrupt.status_code == 201
    doc_id = up_corrupt.json()["document_id"]
    ext_corrupt = client.post(f"/api/v1/quotation-documents/{doc_id}/extract")
    assert ext_corrupt.status_code == 422

    # Corrupted XLSX (valid ZIP signature, broken body)
    up_xlsx = client.post(
        "/api/v1/quotation-documents/upload",
        files={
            "file": (
                "corrupt.xlsx",
                b"PK\x03\x04corrupted-zip-body",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up_xlsx.status_code == 201
    xlsx_id = up_xlsx.json()["document_id"]
    ext_xlsx = client.post(f"/api/v1/quotation-documents/{xlsx_id}/extract")
    assert ext_xlsx.status_code == 422


def test_sample_quotation_documents_pipeline(isolated_tmp_dir: Path) -> None:
    """All 5 sample documents in data/sample_quotations/ ingest with expected status."""
    samples_dir = Path(__file__).resolve().parents[2] / "data" / "sample_quotations"
    expected_statuses = {
        "sample_1_standard.pdf": "validated",
        "sample_2_multi_item.pdf": "validated",
        "sample_3_excel.xlsx": "validated",
        "sample_4_incomplete.pdf": "needs_review",
        "sample_5_inconsistent_financials.pdf": "needs_review",
    }
    client = TestClient(app)
    for filename, expected_status in expected_statuses.items():
        path = samples_dir / filename
        assert path.exists(), f"Missing sample document: {path}"
        content_type = (
            "application/pdf"
            if filename.endswith(".pdf")
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        _, extracted = _upload_and_extract(client, filename, path.read_bytes(), content_type)
        assert extracted["status"] == expected_status, (
            f"{filename}: expected {expected_status}, got {extracted['status']} "
            f"(issues={extracted['validation_issues']})"
        )
