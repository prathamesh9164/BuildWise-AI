"""Generator for the 10 construction material categories and catalog materials."""

from decimal import Decimal

import numpy as np
from sqlalchemy.orm import Session

from app.models.materials import Material, MaterialCategory

# 10 required categories with realistic material templates (synthetic illustrative prices)
CATEGORY_CATALOG: list[dict[str, object]] = [
    {
        "code": "CAT-CEM",
        "name": "Cement",
        "description": "Hydraulic binders, Portland cements, and ready-mix formulations.",
        "items": [
            ("OPC 53 Grade Cement", "bag", 415.0, {"grade": "OPC-53", "weight_kg": 50, "brand": "SahyadriCem"}),
            ("PPC Pozzolana Cement", "bag", 390.0, {"grade": "PPC", "weight_kg": 50, "brand": "DeccanBond"}),
            ("Sulphate Resistant Cement", "bag", 465.0, {"grade": "SRC", "weight_kg": 50, "brand": "KonkanCrete"}),
        ],
    },
    {
        "code": "CAT-STL",
        "name": "Steel",
        "description": "Reinforcement bars, structural sections, and binding wire.",
        "items": [
            ("TMT Rebar 12mm Fe-550D", "mt", 58500.0, {"grade": "Fe-550D", "diameter_mm": 12, "brand": "WesternSteel"}),
            ("TMT Rebar 16mm Fe-550D", "mt", 59200.0, {"grade": "Fe-550D", "diameter_mm": 16, "brand": "WesternSteel"}),
            ("Structural I-Beam ISMB 200", "mt", 64000.0, {"grade": "E250", "section": "ISMB-200", "brand": "BharatStruct"}),
        ],
    },
    {
        "code": "CAT-AGG",
        "name": "Aggregates",
        "description": "Crushed stone aggregates, M-Sand, and river sand substitutes.",
        "items": [
            ("Crushed Stone Aggregate 20mm", "mt", 950.0, {"size_mm": 20, "type": "basalt", "brand": "PuneQuarry"}),
            ("Manufactured Sand (M-Sand)", "mt", 1100.0, {"zone": "Zone-II", "washed": True, "brand": "DeccanSand"}),
            ("Crushed Stone Aggregate 10mm", "mt", 980.0, {"size_mm": 10, "type": "basalt", "brand": "PuneQuarry"}),
        ],
    },
    {
        "code": "CAT-MAS",
        "name": "Masonry",
        "description": "AAC blocks, clay bricks, and block-joining mortar.",
        "items": [
            ("AAC Block 600x200x150mm", "cbm", 3850.0, {"density_kg_m3": 600, "compressive_mpa": 4.0, "brand": "AeroBlock"}),
            ("Red Clay Wire-Cut Bricks", "unit", 9.5, {"class": "A", "dimensions_mm": "230x110x75", "brand": "NashikKiln"}),
            ("AAC Block Joining Mortar", "bag", 340.0, {"weight_kg": 40, "type": "polymer_modified", "brand": "AeroFix"}),
        ],
    },
    {
        "code": "CAT-TIL",
        "name": "Tiles and flooring",
        "description": "Vitrified tiles, anti-skid ceramic tiles, and tile adhesives.",
        "items": [
            ("Double-Charge Vitrified Tile 600x600mm", "sqm", 720.0, {"finish": "glossy", "thickness_mm": 9.5, "brand": "KaveriCeramics"}),
            ("Anti-Skid Parking Tile 300x300mm", "sqm", 540.0, {"finish": "matte", "slip_rating": "R11", "brand": "KaveriCeramics"}),
            ("Polymer Tile Adhesive Type-2", "bag", 480.0, {"weight_kg": 20, "standard": "IS-15477", "brand": "GripTile"}),
        ],
    },
    {
        "code": "CAT-PLM",
        "name": "Plumbing",
        "description": "CPVC, UPVC, SWR piping, and brass valves.",
        "items": [
            ("CPVC SDR-11 Pipe 25mm (3m)", "unit", 410.0, {"material": "CPVC", "pressure_class": "SDR-11", "brand": "FlowGuardSyn"}),
            ("SWR UPVC Pipe 110mm (3m)", "unit", 690.0, {"material": "UPVC", "type": "Type-B", "brand": "AquaLineSyn"}),
            ("Brass Ball Valve 25mm Heavy", "unit", 520.0, {"material": "brass", "pressure_bar": 16, "brand": "ValveTechSyn"}),
        ],
    },
    {
        "code": "CAT-ELC",
        "name": "Electrical",
        "description": "FR-LSH copper cables, MCB distribution boards, and PVC conduits.",
        "items": [
            ("FR-LSH Copper Cable 2.5 sqmm (90m)", "coil", 2450.0, {"conductor": "copper", "insulation": "FR-LSH", "brand": "VoltSafeSyn"}),
            ("FRLS Armoured Cable 4C 16 sqmm", "meter", 485.0, {"cores": 4, "armoured": True, "brand": "VoltSafeSyn"}),
            ("Rigid PVC Conduit 25mm Heavy (3m)", "unit", 145.0, {"wall": "heavy", "color": "grey", "brand": "ConduitPro"}),
        ],
    },
    {
        "code": "CAT-CHM",
        "name": "Chemicals and paints",
        "description": "Waterproofing compounds, admixtures, and exterior emulsions.",
        "items": [
            ("Integral Waterproofing Admixture (20L)", "drum", 2850.0, {"base": "lignosulphonate", "dosage": "200ml_per_bag", "brand": "SealShield"}),
            ("Exterior Acrylic Emulsion Paint (20L)", "bucket", 4600.0, {"finish": "matte", "voc": "low", "brand": "ColorCrete"}),
            ("Epoxy Tile Grout 5kg Kit", "kit", 1650.0, {"components": 3, "chemical_resistant": True, "brand": "SealShield"}),
        ],
    },
    {
        "code": "CAT-WOD",
        "name": "Wood and hardware",
        "description": "Shuttering plywood, flush doors, and architectural hardware.",
        "items": [
            ("Marine Shuttering Plywood 12mm (8x4)", "sheet", 1950.0, {"grade": "BWP", "film_faced": True, "brand": "TimberCore"}),
            ("Commercial Flush Door 32mm", "sqm", 1680.0, {"core": "pinewood", "thickness_mm": 32, "brand": "TimberCore"}),
            ("SS-304 Heavy Door Hinges 125mm", "pair", 380.0, {"grade": "SS-304", "thickness_mm": 3.0, "brand": "HingeCraft"}),
        ],
    },
    {
        "code": "CAT-ROF",
        "name": "Roofing and insulation",
        "description": "Color-coated roofing sheets, rockwool insulation, and APP membranes.",
        "items": [
            ("Galvalume Colour-Coated Sheet 0.50mm", "sqm", 610.0, {"thickness_mm": 0.50, "coating": "AZ150", "brand": "RoofSpanSyn"}),
            ("Rockwool Thermal Insulation Slab 50mm", "sqm", 340.0, {"density_kg_m3": 48, "thickness_mm": 50, "brand": "ThermGuard"}),
            ("APP Waterproofing Membrane 4mm (10sqm)", "roll", 2750.0, {"thickness_mm": 4.0, "reinforcement": "polyester", "brand": "RoofSpanSyn"}),
        ],
    },
]


def generate_materials(
    session: Session,
    count: int,
    rng: np.random.Generator,
) -> list[Material]:
    """Create the 10 material categories and `count` catalog materials."""
    categories: list[MaterialCategory] = []
    for cat in CATEGORY_CATALOG:
        categories.append(
            MaterialCategory(
                code=str(cat["code"]),
                name=str(cat["name"]),
                description=str(cat["description"]),
            )
        )
    session.add_all(categories)
    session.flush()

    # Flatten templates so first 30 materials cover all 3 templates across all 10 categories
    templates: list[tuple[MaterialCategory, str, str, float, dict[str, object]]] = []
    for cat_obj, cat_def in zip(categories, CATEGORY_CATALOG, strict=True):
        for name, uom, base_price, specs in cat_def["items"]:  # type: ignore[attr-defined]
            templates.append((cat_obj, name, uom, base_price, specs))

    materials: list[Material] = []
    for idx in range(count):
        cat_obj, base_name, uom, base_price, base_specs = templates[idx % len(templates)]
        variant_suffix = "" if idx < len(templates) else f" Variant-{(idx // len(templates)) + 1}"
        # Slight deterministic price variation for scaled variants
        price_factor = 1.0 if idx < len(templates) else float(rng.uniform(0.92, 1.12))
        unit_price = Decimal(str(round(base_price * price_factor, 2)))

        specs = dict(base_specs)
        specs["synthetic"] = True
        materials.append(
            Material(
                sku=f"MAT-{idx + 1:04d}",
                name=f"{base_name}{variant_suffix}",
                category_id=cat_obj.id,
                unit_of_measure=uom,
                standard_unit_price=unit_price,
                currency="INR",
                specifications=specs,
                is_active=True,
            )
        )

    session.add_all(materials)
    session.flush()
    return materials
