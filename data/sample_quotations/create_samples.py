"""Generate 5 fictional sample supplier quotation documents (PDF and Excel)."""

from pathlib import Path

import fitz  # PyMuPDF
from openpyxl import Workbook

SAMPLES_DIR = Path(__file__).resolve().parent


def _write_pdf(path: Path, lines: list[str]) -> None:
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    y = 45
    for line in lines:
        page.insert_text((36, y), line, fontsize=9, fontname="helv")
        y += 15
        if y > 555:
            page = doc.new_page(width=842, height=595)
            y = 45
    doc.save(path)
    doc.close()


def create_sample_quotations(output_dir: Path | None = None) -> list[Path]:
    """Create the 5 required synthetic sample quotation documents."""
    target = output_dir or SAMPLES_DIR
    target.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    # 1. Standard PDF quotation
    p1 = target / "sample_1_standard.pdf"
    _write_pdf(
        p1,
        [
            "SUPPLIER QUOTATION - SYNTHETIC",
            "Vendor Name: Sahyadri Aggregates & Cement #1",
            "Address: Plot 14, MIDC Bhosari, Pune, Maharashtra",
            "Contact Person: Rohan Kulkarni",
            "Contact Email: sales.vnd0001@synthetic-vendor.local",
            "Contact Phone: +91-9800010001",
            "Synthetic Tax ID: 27SYNTH00001Z1",
            "Quotation Number: QT-SYN-STD-001",
            "Quotation Date: 2026-06-01",
            "Valid Until: 2026-06-30",
            "Currency: INR",
            "Payment Terms: Net 30 days",
            "Delivery Terms: Ex-Site Pune within 5 days",
            "Tax Mode: Exclusive",
            "ITEM | OPC 53 Grade Cement | SahyadriCem | 50kg HDPE Bag | Grade OPC-53 IS:12269 | 500 | bag | 410.00 | 0 | 18 | 205000.00",
            "Freight: 4500.00",
            "Packaging: 500.00",
            "Other Charges: 0.00",
            "Subtotal: 205000.00",
            "Tax Summary: 36900.00",
            "Grand Total: 246900.00",
        ],
    )
    created.append(p1)

    # 2. PDF with multiple line items
    p2 = target / "sample_2_multi_item.pdf"
    _write_pdf(
        p2,
        [
            "SUPPLIER QUOTATION - MULTI ITEM",
            "Vendor Name: Deccan Steel & Hardware #2",
            "Address: Kalamboli Steel Market, Navi Mumbai, Maharashtra",
            "Contact Person: Sneha Joshi",
            "Contact Email: sales.vnd0002@synthetic-vendor.local",
            "Contact Phone: +91-9800010002",
            "Synthetic Tax ID: 27SYNTH00002Z2",
            "Quotation Number: QT-SYN-MUL-002",
            "Quotation Date: 2026-06-02",
            "Valid Until: 2026-07-02",
            "Currency: INR",
            "Payment Terms: Net 45 days",
            "Delivery Terms: FOR Site Mumbai",
            "Tax Mode: Exclusive",
            "ITEM | TMT Rebar 12mm Fe-550D | WesternSteel | High-ductility rebar | Fe-550D 12mm | 10 | mt | 58000.00 | 5 | 18 | 551000.00",
            "ITEM | TMT Rebar 16mm Fe-550D | WesternSteel | High-ductility rebar | Fe-550D 16mm | 15 | mt | 59000.00 | 5 | 18 | 840750.00",
            "ITEM | Structural I-Beam ISMB 200 | BharatStruct | Rolled steel beam | E250 ISMB-200 | 5 | mt | 64000.00 | 0 | 18 | 320000.00",
            "Freight: 18000.00",
            "Packaging: 2000.00",
            "Other Charges: 1000.00",
            "Subtotal: 1711750.00",
            "Tax Summary: 308115.00",
            "Grand Total: 2040865.00",
        ],
    )
    created.append(p2)

    # 3. Excel quotation
    p3 = target / "sample_3_excel.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Quotation"
    header_rows = [
        ("Vendor Name", "Kaveri Ceramics & Flooring #3"),
        ("Address", "Morbi-Pune Highway Hub, Pune, Maharashtra"),
        ("Contact Person", "Vikram Deshmukh"),
        ("Contact Email", "sales.vnd0003@synthetic-vendor.local"),
        ("Contact Phone", "+91-9800010003"),
        ("Synthetic Tax ID", "27SYNTH00003Z3"),
        ("Quotation Number", "QT-SYN-XLS-003"),
        ("Quotation Date", "2026-06-03"),
        ("Valid Until", "2026-07-03"),
        ("Currency", "INR"),
        ("Payment Terms", "Net 30 days"),
        ("Delivery Terms", "Site Delivery Nashik"),
        ("Tax Mode", "Exclusive"),
        (),
        ("Material", "Brand", "Description", "Specification", "Qty", "Unit", "Unit Price", "Discount %", "GST %", "Line Total"),
        ("Double-Charge Vitrified Tile 600x600mm", "KaveriCeramics", "Flooring tile", "Glossy 9.5mm", 200, "sqm", 720.00, 5, 18, 136800.00),
        ("Polymer Tile Adhesive Type-2", "GripTile", "20kg adhesive bag", "IS-15477 Type-2", 100, "bag", 480.00, 0, 18, 48000.00),
        (),
        ("Freight", 6000.00),
        ("Packaging", 1500.00),
        ("Other Charges", 0.00),
        ("Subtotal", 184800.00),
        ("Tax Summary", 33264.00),
        ("Grand Total", 225564.00),
    ]
    for row in header_rows:
        ws.append(list(row))
    wb.save(p3)
    wb.close()
    created.append(p3)

    # 4. Quotation with incomplete information
    p4 = target / "sample_4_incomplete.pdf"
    _write_pdf(
        p4,
        [
            "SUPPLIER QUOTATION - INCOMPLETE",
            "Vendor Name: Konkan Roofing & Tiles #4",
            "Quotation Number: QT-SYN-INC-004",
            "Quotation Date: 2026-06-05",
            "Currency: INR",
            "ITEM | Galvalume Colour-Coated Sheet 0.50mm | RoofSpanSyn | Roofing sheet | | 120 | sqm | 600.00 | 0 | 18 | 72000.00",
            "Subtotal: 72000.00",
            "Tax Summary: 12960.00",
            "Grand Total: 84960.00",
        ],
    )
    created.append(p4)

    # 5. Quotation with inconsistent financial totals
    p5 = target / "sample_5_inconsistent_financials.pdf"
    _write_pdf(
        p5,
        [
            "SUPPLIER QUOTATION - FINANCIAL MISMATCH",
            "Vendor Name: Apex Construction Trading Co #5",
            "Address: Thane West, Maharashtra",
            "Synthetic Tax ID: 27SYNTH00005Z5",
            "Quotation Number: QT-SYN-ERR-005",
            "Quotation Date: 2026-06-06",
            "Valid Until: 2026-06-25",
            "Currency: INR",
            "Tax Mode: Exclusive",
            "ITEM | AAC Block 600x200x150mm | AeroBlock | Autoclaved block | 600kg/m3 4MPa | 50 | cbm | 3800.00 | 0 | 12 | 195000.00",
            "Freight: 5000.00",
            "Subtotal: 190000.00",
            "Tax Summary: 22800.00",
            "Grand Total: 250000.00",
        ],
    )
    created.append(p5)

    return created


if __name__ == "__main__":
    paths = create_sample_quotations()
    for p in paths:
        print(f"Created sample: {p}")
