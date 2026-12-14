"""PDF text extraction, scanned-PDF detection, and optional OCR fallback."""

from dataclasses import dataclass
from pathlib import Path
import re
import unicodedata

import fitz  # PyMuPDF


@dataclass
class PdfExtractionOutput:
    """Raw and normalized text extracted from a PDF quotation."""

    pages_text: list[str]
    normalized_text: str
    page_count: int
    is_scanned_pdf: bool
    ocr_used: bool
    ocr_warning: str | None = None


def normalize_extracted_text(raw_text: str) -> str:
    """Normalize whitespace, unicode punctuation, and currency symbols."""
    text = unicodedata.normalize("NFKC", raw_text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("₹", "INR ").replace("–", "-").replace("—", "-")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _try_ocr_pages(doc: fitz.Document) -> tuple[list[str], str | None]:
    """Attempt optional Tesseract OCR fallback on scanned PDF pages."""
    try:
        from PIL import Image  # type: ignore[import-not-found]
        import pytesseract  # type: ignore[import-not-found]
    except ImportError:
        return [], "Scanned PDF detected, but pytesseract/Pillow is not installed for OCR fallback."

    ocr_pages: list[str] = []
    try:
        for page in doc:
            pix = page.get_pixmap(dpi=200)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            ocr_pages.append(pytesseract.image_to_string(img))
        return ocr_pages, None
    except Exception as exc:  # noqa: BLE001
        return [], f"Scanned PDF detected, but OCR fallback failed: {type(exc).__name__}."


def extract_pdf_text(
    file_path: Path,
    enable_ocr_fallback: bool = True,
) -> PdfExtractionOutput:
    """Extract text from a PDF using PyMuPDF, with scanned-PDF detection and optional OCR."""
    try:
        doc = fitz.open(file_path)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Corrupted or unreadable PDF document: {type(exc).__name__}") from exc

    try:
        page_count = len(doc)
        if page_count == 0:
            raise ValueError("PDF document contains zero pages.")

        pages_text: list[str] = []
        has_images = False
        for page in doc:
            pages_text.append(page.get_text("text"))
            if page.get_images(full=True):
                has_images = True

        combined_raw = "\n".join(pages_text).strip()
        is_scanned = len(combined_raw) < 30 and (has_images or page_count > 0)
        ocr_used = False
        ocr_warning: str | None = None

        if is_scanned and enable_ocr_fallback:
            ocr_pages, ocr_warning = _try_ocr_pages(doc)
            if ocr_pages and "".join(ocr_pages).strip():
                pages_text = ocr_pages
                combined_raw = "\n".join(pages_text).strip()
                ocr_used = True

        normalized = normalize_extracted_text(combined_raw)
        return PdfExtractionOutput(
            pages_text=pages_text,
            normalized_text=normalized,
            page_count=page_count,
            is_scanned_pdf=is_scanned,
            ocr_used=ocr_used,
            ocr_warning=ocr_warning,
        )
    finally:
        doc.close()
