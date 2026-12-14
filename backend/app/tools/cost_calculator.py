"""Tool 1: Deterministic quotation landed cost calculator using Decimal."""

from decimal import Decimal, ROUND_HALF_UP

from app.tools.exceptions import ToolInputError
from app.tools.schemas import (
    CostCalculationInput,
    CostCalculationOutput,
    CostLineItemBreakdown,
)

TWO_DP = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def calculate_total_cost(payload: CostCalculationInput) -> CostCalculationOutput:
    """Calculate a complete, deterministic quotation cost breakdown.

    Supports multi-line items, percentage or fixed discounts, GST-exclusive and
    GST-inclusive pricing, freight, packaging, and additional charges without
    mutating source inputs.
    """
    breakdowns: list[CostLineItemBreakdown] = []
    subtotal_pretax = Decimal("0.00")
    total_discount = Decimal("0.00")
    total_gst = Decimal("0.00")

    for item in payload.line_items:
        gross = _q2(item.quantity * item.unit_price)

        if item.discount_amount is not None:
            discount = _q2(item.discount_amount)
        else:
            discount = _q2(gross * item.discount_pct / Decimal("100"))

        if discount > gross:
            raise ToolInputError(
                f"Line {item.line_number}: discount ({discount}) cannot exceed gross amount ({gross})."
            )

        net = _q2(gross - discount)

        if payload.tax_mode == "inclusive":
            if item.gst_rate > Decimal("0"):
                taxable = _q2(net / (Decimal("1") + item.gst_rate / Decimal("100")))
                gst_amt = _q2(net - taxable)
            else:
                taxable = net
                gst_amt = Decimal("0.00")
            line_total = net
        else:
            taxable = net
            gst_amt = _q2(taxable * item.gst_rate / Decimal("100"))
            line_total = _q2(taxable + gst_amt)

        subtotal_pretax += taxable
        total_discount += discount
        total_gst += gst_amt

        breakdowns.append(
            CostLineItemBreakdown(
                line_number=item.line_number,
                material_name=item.material_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                gross_amount=gross,
                discount_amount=discount,
                taxable_amount=taxable,
                gst_rate=item.gst_rate,
                gst_amount=gst_amt,
                line_total=line_total,
            )
        )

    grand_total = _q2(
        subtotal_pretax
        + total_gst
        + payload.freight
        + payload.packaging
        + payload.additional_charges
    )

    return CostCalculationOutput(
        currency=payload.currency.upper(),
        tax_mode=payload.tax_mode,
        line_items=breakdowns,
        subtotal_pretax=_q2(subtotal_pretax),
        total_discount=_q2(total_discount),
        total_gst=_q2(total_gst),
        freight=_q2(payload.freight),
        packaging=_q2(payload.packaging),
        additional_charges=_q2(payload.additional_charges),
        grand_total=grand_total,
    )
