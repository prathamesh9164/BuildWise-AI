"""Deterministic field-level and financial validation for extracted quotations."""

from decimal import Decimal

from app.schemas.quotation_documents import (
    ExtractedAdditionalCharges,
    ExtractedQuotationHeader,
    ExtractedQuotationLineItem,
    ExtractedVendorInfo,
    ValidationIssue,
)

TOLERANCE = Decimal("1.00")


def validate_extracted_quotation(
    vendor: ExtractedVendorInfo,
    header: ExtractedQuotationHeader,
    line_items: list[ExtractedQuotationLineItem],
    charges: ExtractedAdditionalCharges,
) -> tuple[list[str], list[str], list[ValidationIssue]]:
    """Validate extracted quotation fields, dates, quantities, and financial math.

    Flags inconsistencies without mutating or silently correcting source values.
    """
    missing_fields: list[str] = []
    ambiguous_fields: list[str] = []
    issues: list[ValidationIssue] = []

    # 1. Required fields check
    if not vendor.vendor_name:
        missing_fields.append("vendor.vendor_name")
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_VENDOR_NAME",
                field="vendor.vendor_name",
                message="Vendor name is missing from the quotation.",
            )
        )
    if not header.quotation_number:
        missing_fields.append("header.quotation_number")
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_QUOTATION_NUMBER",
                field="header.quotation_number",
                message="Quotation number is missing.",
            )
        )
    if header.raw_quotation_date and header.quotation_date is None:
        issues.append(
            ValidationIssue(
                severity="error",
                code="INVALID_QUOTATION_DATE",
                field="header.quotation_date",
                message=f"Could not parse quotation date '{header.raw_quotation_date}'.",
                actual_value=header.raw_quotation_date,
            )
        )
    elif header.quotation_date is None:
        missing_fields.append("header.quotation_date")
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_QUOTATION_DATE",
                field="header.quotation_date",
                message="Quotation date is missing.",
            )
        )

    if header.raw_valid_until and header.valid_until is None:
        issues.append(
            ValidationIssue(
                severity="error",
                code="INVALID_VALID_UNTIL_DATE",
                field="header.valid_until",
                message=f"Could not parse validity date '{header.raw_valid_until}'.",
                actual_value=header.raw_valid_until,
            )
        )
    elif header.valid_until is None:
        missing_fields.append("header.valid_until")
        issues.append(
            ValidationIssue(
                severity="warning",
                code="MISSING_VALID_UNTIL_DATE",
                field="header.valid_until",
                message="Quotation validity date is missing.",
            )
        )

    if header.quotation_date and header.valid_until and header.valid_until < header.quotation_date:
        issues.append(
            ValidationIssue(
                severity="error",
                code="VALID_UNTIL_BEFORE_QUOTATION_DATE",
                field="header.valid_until",
                message="Quotation validity date precedes quotation date.",
                expected_value=f">= {header.quotation_date.isoformat()}",
                actual_value=header.valid_until.isoformat(),
            )
        )

    if header.tax_mode == "unknown":
        ambiguous_fields.append("header.tax_mode")
        issues.append(
            ValidationIssue(
                severity="warning",
                code="AMBIGUOUS_TAX_MODE",
                field="header.tax_mode",
                message="Tax mode (GST exclusive vs. inclusive) was not explicitly stated.",
            )
        )

    if not line_items:
        missing_fields.append("line_items")
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_LINE_ITEMS",
                field="line_items",
                message="No quotation line items could be extracted.",
            )
        )

    # 2. Line-item validation & deterministic financial math
    computed_pretax_sum = Decimal("0.00")
    computed_gst_sum = Decimal("0.00")
    stated_line_total_sum = Decimal("0.00")
    has_all_line_totals = len(line_items) > 0

    for item in line_items:
        prefix = f"line_items[{item.line_number}]"
        if not item.material_name:
            missing_fields.append(f"{prefix}.material_name")
        if not item.specification:
            missing_fields.append(f"{prefix}.specification")
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="MISSING_LINE_SPECIFICATION",
                    field=f"{prefix}.specification",
                    message=f"Line {item.line_number} is missing technical specifications.",
                )
            )
        if item.quantity is None:
            missing_fields.append(f"{prefix}.quantity")
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_QUANTITY",
                    field=f"{prefix}.quantity",
                    message=f"Line {item.line_number} is missing quantity.",
                )
            )
        elif item.quantity <= Decimal("0"):
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="INVALID_QUANTITY",
                    field=f"{prefix}.quantity",
                    message=f"Line {item.line_number} quantity must be greater than zero.",
                    expected_value="> 0",
                    actual_value=str(item.quantity),
                )
            )

        if item.unit_price is None:
            missing_fields.append(f"{prefix}.unit_price")
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_UNIT_PRICE",
                    field=f"{prefix}.unit_price",
                    message=f"Line {item.line_number} is missing unit price.",
                )
            )
        elif item.unit_price < Decimal("0"):
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="NEGATIVE_UNIT_PRICE",
                    field=f"{prefix}.unit_price",
                    message=f"Line {item.line_number} unit price cannot be negative.",
                    expected_value=">= 0",
                    actual_value=str(item.unit_price),
                )
            )

        if item.line_total is None:
            has_all_line_totals = False
            missing_fields.append(f"{prefix}.line_total")
        else:
            stated_line_total_sum += item.line_total
            if item.line_total < Decimal("0"):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="NEGATIVE_LINE_TOTAL",
                        field=f"{prefix}.line_total",
                        message=f"Line {item.line_number} total cannot be negative.",
                        expected_value=">= 0",
                        actual_value=str(item.line_total),
                    )
                )

        if (
            item.quantity is not None
            and item.quantity > Decimal("0")
            and item.unit_price is not None
            and item.unit_price >= Decimal("0")
        ):
            gross = (item.quantity * item.unit_price).quantize(Decimal("0.01"))
            if item.discount_amount is not None:
                discount = item.discount_amount
            elif item.discount_pct is not None:
                discount = (gross * item.discount_pct / Decimal("100")).quantize(Decimal("0.01"))
            else:
                discount = Decimal("0.00")

            net = (gross - discount).quantize(Decimal("0.01"))
            gst_rate = item.gst_rate or Decimal("0.00")

            if header.tax_mode == "inclusive" and gst_rate > Decimal("0"):
                pretax = (net / (Decimal("1") + gst_rate / Decimal("100"))).quantize(Decimal("0.01"))
                gst_amt = (net - pretax).quantize(Decimal("0.01"))
                expected_line_total = net
            else:
                pretax = net
                gst_amt = (net * gst_rate / Decimal("100")).quantize(Decimal("0.01"))
                expected_line_total = net

            computed_pretax_sum += pretax
            computed_gst_sum += gst_amt

            if item.line_total is not None:
                diff_pretax = abs(item.line_total - expected_line_total)
                diff_posttax = abs(item.line_total - (net + gst_amt))
                if header.tax_mode == "inclusive":
                    if diff_pretax > TOLERANCE:
                        issues.append(
                            ValidationIssue(
                                severity="error",
                                code="LINE_TOTAL_MISMATCH",
                                field=f"{prefix}.line_total",
                                message=f"Line {item.line_number} total does not match inclusive calculation.",
                                expected_value=str(expected_line_total),
                                actual_value=str(item.line_total),
                            )
                        )
                elif diff_pretax > TOLERANCE and diff_posttax > TOLERANCE:
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            code="LINE_TOTAL_MISMATCH",
                            field=f"{prefix}.line_total",
                            message=f"Line {item.line_number} total does not match quantity * unit_price - discount.",
                            expected_value=str(expected_line_total),
                            actual_value=str(item.line_total),
                        )
                    )

    # 3. Subtotal, tax, additional charges, and grand total checks
    if charges.subtotal is not None and has_all_line_totals:
        if abs(charges.subtotal - stated_line_total_sum) > TOLERANCE:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="SUBTOTAL_MISMATCH",
                    field="charges.subtotal",
                    message="Stated subtotal does not match sum of extracted line totals.",
                    expected_value=str(stated_line_total_sum),
                    actual_value=str(charges.subtotal),
                )
            )

    freight = charges.freight or Decimal("0.00")
    packaging = charges.packaging or Decimal("0.00")
    other = charges.other_charges or Decimal("0.00")

    if charges.grand_total is None:
        missing_fields.append("charges.grand_total")
        issues.append(
            ValidationIssue(
                severity="error",
                code="MISSING_GRAND_TOTAL",
                field="charges.grand_total",
                message="Grand total is missing from the quotation.",
            )
        )
    else:
        base_subtotal = charges.subtotal if charges.subtotal is not None else stated_line_total_sum
        tax_amt = charges.tax_summary if charges.tax_summary is not None else computed_gst_sum
        if header.tax_mode == "inclusive":
            expected_grand = (base_subtotal + freight + packaging + other).quantize(Decimal("0.01"))
        else:
            expected_grand = (base_subtotal + freight + packaging + other + tax_amt).quantize(
                Decimal("0.01")
            )

        if abs(charges.grand_total - expected_grand) > TOLERANCE:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="GRAND_TOTAL_MISMATCH",
                    field="charges.grand_total",
                    message="Stated grand total does not match subtotal + charges + taxes.",
                    expected_value=str(expected_grand),
                    actual_value=str(charges.grand_total),
                )
            )

    return missing_fields, ambiguous_fields, issues
