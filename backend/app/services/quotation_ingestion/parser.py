"""Structured parser for normalized PDF quotation text."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re

from app.schemas.quotation_documents import (
    ExtractedAdditionalCharges,
    ExtractedQuotationHeader,
    ExtractedQuotationLineItem,
    ExtractedVendorInfo,
    ExtractionEvidence,
)


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    cleaned = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(raw: str | None) -> Decimal | None:
    if not raw:
        return None
    cleaned = re.sub(r"[^\d.\-]", "", raw.replace(",", ""))
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _extract_labeled_value(
    lines: list[str],
    labels: tuple[str, ...],
    field_name: str,
    evidence: list[ExtractionEvidence],
) -> str | None:
    for idx, line in enumerate(lines):
        for label in labels:
            pattern = rf"^{re.escape(label)}\s*[:\-]\s*(.+)$"
            match = re.match(pattern, line, flags=re.IGNORECASE)
            if match:
                val = match.group(1).strip()
                if val:
                    evidence.append(
                        ExtractionEvidence(
                            field=field_name,
                            source_location=f"PDF:line_{idx + 1}",
                            raw_value=val,
                            confidence=0.92,
                        )
                    )
                    return val
    return None


def parse_pdf_quotation_text(
    normalized_text: str,
) -> tuple[
    ExtractedVendorInfo,
    ExtractedQuotationHeader,
    list[ExtractedQuotationLineItem],
    ExtractedAdditionalCharges,
    list[ExtractionEvidence],
]:
    """Parse normalized PDF text into structured quotation components."""
    lines = [line.strip() for line in normalized_text.splitlines() if line.strip()]
    evidence: list[ExtractionEvidence] = []

    vendor = ExtractedVendorInfo(
        vendor_name=_extract_labeled_value(
            lines, ("Vendor Name", "Supplier Name", "From"), "vendor_name", evidence
        ),
        address=_extract_labeled_value(
            lines, ("Address", "Vendor Address"), "address", evidence
        ),
        contact_name=_extract_labeled_value(
            lines, ("Contact Person", "Contact Name"), "contact_name", evidence
        ),
        contact_email=_extract_labeled_value(
            lines, ("Contact Email", "Email"), "contact_email", evidence
        ),
        contact_phone=_extract_labeled_value(
            lines, ("Contact Phone", "Phone", "Tel"), "contact_phone", evidence
        ),
        synthetic_tax_id=_extract_labeled_value(
            lines, ("Synthetic Tax ID", "Tax ID", "GSTIN"), "synthetic_tax_id", evidence
        ),
    )

    raw_q_date = _extract_labeled_value(
        lines, ("Quotation Date", "Quote Date", "Date"), "quotation_date", evidence
    )
    raw_v_date = _extract_labeled_value(
        lines, ("Valid Until", "Validity Date", "Quote Valid Until"), "valid_until", evidence
    )
    raw_tax_mode = _extract_labeled_value(
        lines, ("Tax Mode", "GST Mode", "Pricing Basis"), "tax_mode", evidence
    )
    tax_mode = "unknown"
    if raw_tax_mode:
        lowered = raw_tax_mode.lower()
        if "incl" in lowered:
            tax_mode = "inclusive"
        elif "excl" in lowered:
            tax_mode = "exclusive"

    raw_currency = _extract_labeled_value(lines, ("Currency",), "currency", evidence)
    header = ExtractedQuotationHeader(
        quotation_number=_extract_labeled_value(
            lines, ("Quotation Number", "Quotation No", "Quote No"), "quotation_number", evidence
        ),
        quotation_date=_parse_date(raw_q_date),
        valid_until=_parse_date(raw_v_date),
        currency=raw_currency.upper() if raw_currency else None,
        payment_terms=_extract_labeled_value(
            lines, ("Payment Terms",), "payment_terms", evidence
        ),
        delivery_terms=_extract_labeled_value(
            lines, ("Delivery Terms",), "delivery_terms", evidence
        ),
        tax_mode=tax_mode,  # type: ignore[arg-type]
        raw_quotation_date=raw_q_date,
        raw_valid_until=raw_v_date,
    )

    # Parse pipe-delimited or structured ITEM lines:
    # e.g. "ITEM | Material | Brand | Description | Spec | Qty | Unit | UnitPrice | Disc% | GST% | LineTotal"
    line_items: list[ExtractedQuotationLineItem] = []
    for idx, line in enumerate(lines):
        if line.upper().startswith("ITEM|") or line.upper().startswith("ITEM |"):
            parts = [p.strip() for p in line.split("|")][1:]
            # Pad to 10 columns
            while len(parts) < 10:
                parts.append("")
            mat_name, brand, desc, spec, qty_s, unit, price_s, disc_s, gst_s, total_s = parts[:10]
            line_items.append(
                ExtractedQuotationLineItem(
                    line_number=len(line_items) + 1,
                    material_name=mat_name or None,
                    brand=brand or None,
                    description=desc or None,
                    specification=spec or None,
                    quantity=_parse_decimal(qty_s),
                    unit=unit or None,
                    unit_price=_parse_decimal(price_s),
                    discount_pct=_parse_decimal(disc_s),
                    gst_rate=_parse_decimal(gst_s),
                    line_total=_parse_decimal(total_s),
                    raw_values={"raw_line": line, "line_index": idx + 1},
                )
            )

    charges = ExtractedAdditionalCharges(
        freight=_parse_decimal(
            _extract_labeled_value(lines, ("Freight", "Freight Charges"), "freight", evidence)
        ),
        packaging=_parse_decimal(
            _extract_labeled_value(lines, ("Packaging", "Packaging Charges"), "packaging", evidence)
        ),
        other_charges=_parse_decimal(
            _extract_labeled_value(lines, ("Other Charges",), "other_charges", evidence)
        ),
        tax_summary=_parse_decimal(
            _extract_labeled_value(lines, ("Tax Summary", "Total GST", "GST Amount"), "tax_summary", evidence)
        ),
        subtotal=_parse_decimal(
            _extract_labeled_value(lines, ("Subtotal", "Sub Total"), "subtotal", evidence)
        ),
        grand_total=_parse_decimal(
            _extract_labeled_value(lines, ("Grand Total", "Total Amount"), "grand_total", evidence)
        ),
    )
    return vendor, header, line_items, charges, evidence
