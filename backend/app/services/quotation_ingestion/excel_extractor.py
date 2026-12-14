"""Excel (.xlsx) quotation worksheet and table extraction using openpyxl."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from typing import Any

from openpyxl import load_workbook

from app.schemas.quotation_documents import (
    ExtractedAdditionalCharges,
    ExtractedQuotationHeader,
    ExtractedQuotationLineItem,
    ExtractedVendorInfo,
    ExtractionEvidence,
)

HEADER_KEY_ALIASES: dict[str, str] = {
    "vendor name": "vendor_name",
    "supplier name": "vendor_name",
    "address": "address",
    "vendor address": "address",
    "contact name": "contact_name",
    "contact person": "contact_name",
    "contact email": "contact_email",
    "email": "contact_email",
    "contact phone": "contact_phone",
    "phone": "contact_phone",
    "gstin": "synthetic_tax_id",
    "tax id": "synthetic_tax_id",
    "synthetic tax id": "synthetic_tax_id",
    "quotation number": "quotation_number",
    "quote no": "quotation_number",
    "quotation no": "quotation_number",
    "quotation date": "quotation_date",
    "quote date": "quotation_date",
    "valid until": "valid_until",
    "validity date": "valid_until",
    "currency": "currency",
    "payment terms": "payment_terms",
    "delivery terms": "delivery_terms",
    "tax mode": "tax_mode",
    "gst mode": "tax_mode",
    "freight": "freight",
    "packaging": "packaging",
    "other charges": "other_charges",
    "tax summary": "tax_summary",
    "total gst": "tax_summary",
    "subtotal": "subtotal",
    "grand total": "grand_total",
}

COLUMN_ALIASES: dict[str, str] = {
    "material": "material_name",
    "material name": "material_name",
    "item": "material_name",
    "brand": "brand",
    "description": "description",
    "spec": "specification",
    "specification": "specification",
    "qty": "quantity",
    "quantity": "quantity",
    "unit": "unit",
    "uom": "unit",
    "unit price": "unit_price",
    "rate": "unit_price",
    "discount %": "discount_pct",
    "discount": "discount_pct",
    "discount amount": "discount_amount",
    "gst %": "gst_rate",
    "gst rate": "gst_rate",
    "gst": "gst_rate",
    "line total": "line_total",
    "amount": "line_total",
    "total": "line_total",
}


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, Decimal):
        return val
    if isinstance(val, (int, float)):
        return Decimal(str(val))
    cleaned = re.sub(r"[^\d.\-]", "", str(val).replace(",", ""))
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _to_date(val: Any) -> tuple[date | None, str | None]:
    if val is None:
        return None, None
    if isinstance(val, datetime):
        return val.date(), val.date().isoformat()
    if isinstance(val, date):
        return val, val.isoformat()
    raw = str(val).strip()
    if not raw:
        return None, None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw, fmt).date(), raw
        except ValueError:
            continue
    return None, raw


def extract_excel_quotation(
    file_path: Path,
) -> tuple[
    ExtractedVendorInfo,
    ExtractedQuotationHeader,
    list[ExtractedQuotationLineItem],
    ExtractedAdditionalCharges,
    list[ExtractionEvidence],
    dict[str, Any],
]:
    """Extract vendor, header, line items, and charges from an .xlsx quotation."""
    try:
        wb = load_workbook(filename=file_path, data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Corrupted or unreadable Excel (.xlsx) file: {type(exc).__name__}") from exc

    try:
        if not wb.sheetnames:
            raise ValueError("Excel workbook contains no worksheets.")

        ws = wb[wb.sheetnames[0]]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]

        kv: dict[str, Any] = {}
        evidence: list[ExtractionEvidence] = []
        table_header_idx: int | None = None
        col_map: dict[int, str] = {}

        for r_idx, row in enumerate(rows):
            non_empty = [(c_idx, cell) for c_idx, cell in enumerate(row) if cell is not None and str(cell).strip() != ""]
            if not non_empty:
                continue

            # Detect line-item table header row
            matched_cols: dict[int, str] = {}
            for c_idx, cell in non_empty:
                norm_cell = str(cell).strip().lower().rstrip(":")
                if norm_cell in COLUMN_ALIASES:
                    matched_cols[c_idx] = COLUMN_ALIASES[norm_cell]

            if len(matched_cols) >= 3 and table_header_idx is None:
                table_header_idx = r_idx
                col_map = matched_cols
                continue

            # Key-value pairs outside the item table (e.g. col A = key, col B = val)
            if len(non_empty) >= 2:
                raw_key = str(non_empty[0][1]).strip().lower().rstrip(":")
                canonical_key = HEADER_KEY_ALIASES.get(raw_key)
                if canonical_key:
                    val = non_empty[1][1]
                    kv[canonical_key] = val
                    evidence.append(
                        ExtractionEvidence(
                            field=canonical_key,
                            source_location=f"{ws.title}!R{r_idx + 1}",
                            raw_value=str(val),
                            confidence=0.95,
                        )
                    )

        # Parse line items
        line_items: list[ExtractedQuotationLineItem] = []
        if table_header_idx is not None:
            for r_idx in range(table_header_idx + 1, len(rows)):
                row = rows[r_idx]
                row_dict: dict[str, Any] = {}
                raw_row: dict[str, Any] = {}
                for c_idx, field_name in col_map.items():
                    cell_val = row[c_idx] if c_idx < len(row) else None
                    row_dict[field_name] = cell_val
                    raw_row[field_name] = str(cell_val) if cell_val is not None else None

                mat_name = row_dict.get("material_name")
                if mat_name is None or str(mat_name).strip() == "":
                    # Stop if we hit summary rows after the table
                    first_text = next((str(c).strip().lower() for c in row if c is not None), "")
                    if first_text.rstrip(":") in HEADER_KEY_ALIASES:
                        break
                    continue
                if str(mat_name).strip().lower().rstrip(":") in HEADER_KEY_ALIASES:
                    break

                line_items.append(
                    ExtractedQuotationLineItem(
                        line_number=len(line_items) + 1,
                        material_name=str(mat_name).strip(),
                        brand=str(row_dict["brand"]).strip() if row_dict.get("brand") is not None else None,
                        description=str(row_dict["description"]).strip() if row_dict.get("description") is not None else None,
                        specification=str(row_dict["specification"]).strip() if row_dict.get("specification") is not None else None,
                        quantity=_to_decimal(row_dict.get("quantity")),
                        unit=str(row_dict["unit"]).strip() if row_dict.get("unit") is not None else None,
                        unit_price=_to_decimal(row_dict.get("unit_price")),
                        discount_pct=_to_decimal(row_dict.get("discount_pct")),
                        discount_amount=_to_decimal(row_dict.get("discount_amount")),
                        gst_rate=_to_decimal(row_dict.get("gst_rate")),
                        line_total=_to_decimal(row_dict.get("line_total")),
                        raw_values=raw_row,
                    )
                )

        q_date, raw_q_date = _to_date(kv.get("quotation_date"))
        v_date, raw_v_date = _to_date(kv.get("valid_until"))
        tax_mode_raw = str(kv.get("tax_mode", "")).strip().lower()
        if "incl" in tax_mode_raw:
            tax_mode = "inclusive"
        elif "excl" in tax_mode_raw:
            tax_mode = "exclusive"
        else:
            tax_mode = "unknown"

        vendor = ExtractedVendorInfo(
            vendor_name=str(kv["vendor_name"]).strip() if kv.get("vendor_name") is not None else None,
            address=str(kv["address"]).strip() if kv.get("address") is not None else None,
            contact_name=str(kv["contact_name"]).strip() if kv.get("contact_name") is not None else None,
            contact_email=str(kv["contact_email"]).strip() if kv.get("contact_email") is not None else None,
            contact_phone=str(kv["contact_phone"]).strip() if kv.get("contact_phone") is not None else None,
            synthetic_tax_id=str(kv["synthetic_tax_id"]).strip() if kv.get("synthetic_tax_id") is not None else None,
        )
        header = ExtractedQuotationHeader(
            quotation_number=str(kv["quotation_number"]).strip() if kv.get("quotation_number") is not None else None,
            quotation_date=q_date,
            valid_until=v_date,
            currency=str(kv["currency"]).strip().upper() if kv.get("currency") is not None else None,
            payment_terms=str(kv["payment_terms"]).strip() if kv.get("payment_terms") is not None else None,
            delivery_terms=str(kv["delivery_terms"]).strip() if kv.get("delivery_terms") is not None else None,
            tax_mode=tax_mode,  # type: ignore[arg-type]
            raw_quotation_date=raw_q_date,
            raw_valid_until=raw_v_date,
        )
        charges = ExtractedAdditionalCharges(
            freight=_to_decimal(kv.get("freight")),
            packaging=_to_decimal(kv.get("packaging")),
            other_charges=_to_decimal(kv.get("other_charges")),
            tax_summary=_to_decimal(kv.get("tax_summary")),
            subtotal=_to_decimal(kv.get("subtotal")),
            grand_total=_to_decimal(kv.get("grand_total")),
            raw_values={k: str(v) for k, v in kv.items() if k in {"freight", "packaging", "other_charges", "tax_summary", "subtotal", "grand_total"}},
        )
        raw_audit = {
            "sheet_name": ws.title,
            "row_count": len(rows),
            "extracted_kv": {k: str(v) for k, v in kv.items()},
        }
        return vendor, header, line_items, charges, evidence, raw_audit
    finally:
        wb.close()
