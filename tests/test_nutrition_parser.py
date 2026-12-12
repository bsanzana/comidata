"""Unit tests for nutrition OCR parsing and net content extraction."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parsers import parse_net_content
from worker.nutrition_parser import (
    compute_protein_economics,
    parse_nutrition_from_ocr,
    reparse_nutrients_from_raw_rows,
)


def test_parse_net_content_variants():
    assert parse_net_content("Leche Semidescremada 1 L") == (1000.0, "ml")
    assert parse_net_content("Yogurt Batido 6 x 125 g") == (750.0, "g")
    assert parse_net_content("Bebida Láctea Original Multipack Botella 6 Un x 80 ml") == (480.0, "ml")
    assert parse_net_content("Yoghurt Batido Pack Multisabor 12 Un x 125 g") == (1500.0, "g")
    assert parse_net_content("Probiótico UNO Frutilla Pack 18 Botellas 80 ml c/u") == (1440.0, "ml")
    assert parse_net_content("Bebida Láctea Probiótico UNO Sabor Frutilla Pack 12 Caja 80 ml") == (960.0, "ml")
    assert parse_net_content("Yoghurt Batido Yoghito Sabor Frutilla Pack 6 Caja 690 gr") == (690.0, "g")
    assert parse_net_content("Queso Gauda Laminado 250 gr") == (250.0, "g")
    assert parse_net_content("Bebida Láctea 200 ml") == (200.0, "ml")


def test_parse_nutrition_from_ocr_chilean_table():
    # Simulated RapidOCR output matching img_2.jpg layout
    raw_boxes = [
        ([[50, 20], [350, 20], [350, 40], [50, 40]], "INFORMACIÓN NUTRICIONAL", 0.99),
        ([[50, 50], [300, 50], [300, 70], [50, 70]], "Porción: 1 Taza (200 ml)", 0.98),
        ([[50, 80], [300, 80], [300, 100], [50, 100]], "Porciones por envase: 5", 0.98),
        ([[300, 110], [380, 110], [380, 130], [300, 130]], "100ml", 0.99),
        ([[420, 110], [520, 110], [520, 130], [420, 130]], "1 Porción", 0.99),
        ([[50, 140], [220, 140], [220, 160], [50, 160]], "Energía (kCal)", 0.99),
        ([[320, 140], [360, 140], [360, 160], [320, 160]], "45", 0.99),
        ([[450, 140], [490, 140], [490, 160], [450, 160]], "90", 0.99),
        ([[50, 170], [220, 170], [220, 190], [50, 190]], "Proteínas (g)", 0.99),
        ([[320, 170], [360, 170], [360, 190], [320, 190]], "3,1", 0.99),
        ([[450, 170], [490, 170], [490, 190], [450, 190]], "6,2", 0.99),
        ([[50, 200], [220, 200], [220, 220], [50, 220]], "Grasas Totales (g)", 0.98),
        ([[320, 200], [360, 200], [360, 220], [320, 220]], "1,5", 0.98),
        ([[450, 200], [490, 200], [490, 220], [450, 220]], "3", 0.98),
        ([[50, 230], [220, 230], [220, 250], [50, 250]], "Sodio (mg)", 0.99),
        ([[320, 230], [360, 230], [360, 250], [320, 250]], "44", 0.99),
        ([[450, 230], [490, 230], [490, 250], [450, 250]], "88", 0.99),
    ]

    parsed = parse_nutrition_from_ocr(raw_boxes)
    assert parsed is not None
    assert parsed["serving_size_value"] == 200.0
    assert parsed["serving_size_unit"] == "ml"
    assert parsed["servings_per_container"] == 5.0
    assert parsed["energy_kcal_per_100"] == 45.0
    assert parsed["protein_g_per_100"] == 3.1
    assert parsed["total_fat_g_per_100"] == 1.5
    assert parsed["sodium_mg_per_100"] == 44.0
    assert parsed["energy_kcal_per_serving"] == 90.0
    assert parsed["protein_g_per_serving"] == 6.2
    assert parsed["total_fat_g_per_serving"] == 3.0
    assert parsed["sodium_mg_per_serving"] == 88.0

    total_prot, clp_per_g = compute_protein_economics(3.1, 1000.0, 1000)
    assert total_prot == 31.0
    assert clp_per_g == 32.26


def test_parse_nutrition_bidirectional_standardization_and_fallbacks():
    # 1. OCR with only 100g column + serving size (150 g) -> auto-computes *_per_serving
    raw_only_100 = [
        ([[50, 20], [350, 20], [350, 40], [50, 40]], "INFORMACIÓN NUTRICIONAL", 0.99),
        ([[50, 50], [300, 50], [300, 70], [50, 70]], "Porción: 1 pote (150 g)", 0.98),
        ([[50, 80], [300, 80], [300, 100], [50, 100]], "Porciones por envase: 4", 0.98),
        ([[300, 110], [380, 110], [380, 130], [300, 130]], "100 g", 0.99),
        ([[50, 140], [220, 140], [220, 160], [50, 160]], "Energía (kCal)", 0.99),
        ([[320, 140], [360, 140], [360, 160], [320, 160]], "80", 0.99),
        ([[50, 170], [220, 170], [220, 190], [50, 190]], "Proteínas (g)", 0.99),
        ([[320, 170], [360, 170], [360, 190], [320, 190]], "10", 0.99),
        ([[50, 200], [220, 200], [220, 220], [50, 220]], "Sodio (mg)", 0.99),
        ([[320, 200], [360, 200], [360, 220], [320, 220]], "50", 0.99),
    ]
    parsed_100 = parse_nutrition_from_ocr(raw_only_100)
    assert parsed_100 is not None
    assert parsed_100["protein_g_per_100"] == 10.0
    assert parsed_100["protein_g_per_serving"] == 15.0
    assert parsed_100["energy_kcal_per_serving"] == 120.0
    assert parsed_100["sodium_mg_per_serving"] == 75.0

    # 2. OCR with only "1 Porción" column + serving size (200 ml) -> auto-computes *_per_100
    raw_only_serving = [
        ([[50, 20], [350, 20], [350, 40], [50, 40]], "INFORMACIÓN NUTRICIONAL", 0.99),
        ([[50, 50], [300, 50], [300, 70], [50, 70]], "Porción: 1 vaso (200 ml)", 0.98),
        ([[50, 80], [300, 80], [300, 100], [50, 100]], "Porciones por envase: 5", 0.98),
        ([[420, 110], [520, 110], [520, 130], [420, 130]], "1 Porción", 0.99),
        ([[50, 140], [220, 140], [220, 160], [50, 160]], "Energía (kCal)", 0.99),
        ([[450, 140], [490, 140], [490, 160], [450, 160]], "120", 0.99),
        ([[50, 170], [220, 170], [220, 190], [50, 190]], "Proteínas (g)", 0.99),
        ([[450, 170], [490, 170], [490, 190], [450, 190]], "8,0", 0.99),
        ([[50, 200], [220, 200], [220, 220], [50, 220]], "Sodio (mg)", 0.99),
        ([[450, 200], [490, 200], [490, 220], [450, 220]], "90", 0.99),
    ]
    parsed_srv = parse_nutrition_from_ocr(raw_only_serving)
    assert parsed_srv is not None
    assert parsed_srv["protein_g_per_serving"] == 8.0
    assert parsed_srv["protein_g_per_100"] == 4.0
    assert parsed_srv["energy_kcal_per_100"] == 60.0
    assert parsed_srv["sodium_mg_per_100"] == 45.0

    # 3. compute_protein_economics fallbacks when net_content_value or protein_g_per_100 is missing
    # Missing net_content_value -> falls back to serving_size_value * servings_per_container (150 * 4 = 600g -> 60g prot)
    tot_1, clp_1 = compute_protein_economics(
        protein_g_per_100=10.0,
        net_content_value=None,
        price_current=2400,
        protein_g_per_serving=15.0,
        serving_size_value=150.0,
        servings_per_container=4.0,
    )
    assert tot_1 == 60.0
    assert clp_1 == 40.0

    # Missing protein_g_per_100 AND net_content_value -> falls back to protein_g_per_serving * servings_per_container
    tot_2, clp_2 = compute_protein_economics(
        protein_g_per_100=None,
        net_content_value=None,
        price_current=1800,
        protein_g_per_serving=12.0,
        serving_size_value=None,
        servings_per_container=3.0,
    )
    assert tot_2 == 36.0
    assert clp_2 == 50.0


def test_parse_nutrition_ocr_typos_porci6n_fullwidth_colons_and_dual_measures():
    # Real-world OCR edge cases: "Porci6n: 1 Cda (30 g)", "Porcionesporenvase：13",
    # followed by "100g | 1 Porcion" column header row (must NOT overwrite serving_size_value with 100g!),
    # and powder serving lines like "Porcion (200 ml): 3 cucharaditas colmadas (25g)" (must pick 25g, not 200ml).
    raw_typo_boxes = [
        ([[50, 20], [350, 20], [350, 40], [50, 40]], "INFORMACIÓN NUTRICIONAL", 0.99),
        ([[50, 50], [300, 50], [300, 70], [50, 70]], "Porci6n: 1 Cda (30 g)", 0.96),
        ([[50, 80], [300, 80], [300, 100], [50, 100]], "Porcionesporenvase：13 aprox", 0.95),
        ([[300, 110], [380, 110], [380, 130], [300, 130]], "100g", 0.99),
        ([[420, 110], [520, 110], [520, 130], [420, 130]], "1 Porcion", 0.99),
        ([[50, 140], [220, 140], [220, 160], [50, 160]], "Energia (kCal)", 0.99),
        ([[320, 140], [360, 140], [360, 160], [320, 160]], "108", 0.99),
        ([[450, 140], [490, 140], [490, 160], [450, 160]], "32,4", 0.99),
        ([[50, 170], [220, 170], [220, 190], [50, 190]], "Proteinas (g)", 0.99),
        ([[320, 170], [360, 170], [360, 190], [320, 190]], "6.8", 0.99),
        ([[450, 170], [490, 170], [490, 190], [450, 190]], "2,0", 0.99),
        ([[50, 200], [220, 200], [220, 220], [50, 220]], "Sodio (mg)", 0.99),
        ([[320, 200], [360, 200], [360, 220], [320, 220]], "162", 0.99),
        ([[450, 200], [490, 200], [490, 220], [450, 220]], "48.6", 0.99),
    ]
    parsed = parse_nutrition_from_ocr(raw_typo_boxes)
    assert parsed is not None
    assert parsed["serving_size_value"] == 30.0
    assert parsed["serving_size_unit"] == "g"
    assert parsed["servings_per_container"] == 13.0
    assert parsed["protein_g_per_100"] == 6.8
    assert parsed["protein_g_per_serving"] == 2.0

    # Powdered milk with "Porcion (200 ml): 3 cucharaditas colmadas (25g)" and only 100g column
    raw_powder = [
        ([[50, 20], [350, 20], [350, 40], [50, 40]], "INFORMACION NUTRICIONAL", 0.99),
        ([[50, 50], [450, 50], [450, 70], [50, 70]], "Porcion (200 ml:3 cucharaditas colmadas (25g) disueltas en", 0.97),
        ([[50, 80], [300, 80], [300, 100], [50, 100]], "Porcionesporenvase:28vasos", 0.98),
        ([[300, 110], [380, 110], [380, 130], [300, 130]], "100g", 0.99),
        ([[420, 110], [520, 110], [520, 130], [420, 130]], "Porcion", 0.99),
        ([[50, 140], [220, 140], [220, 160], [50, 160]], "Energia (kcal)", 0.99),
        ([[320, 140], [360, 140], [360, 160], [320, 160]], "469", 0.99),
        ([[50, 170], [220, 170], [220, 190], [50, 190]], "Proteinas(g)", 0.99),
        ([[320, 170], [360, 170], [360, 190], [320, 190]], "22,0", 0.99),
        ([[50, 200], [220, 200], [220, 220], [50, 220]], "H. de C. disp (g)", 0.99),
        ([[320, 200], [360, 200], [360, 220], [320, 220]], "49,5", 0.99),
    ]
    parsed_powder = parse_nutrition_from_ocr(raw_powder)
    assert parsed_powder is not None
    assert parsed_powder["serving_size_value"] == 25.0
    assert parsed_powder["serving_size_unit"] == "g"
    assert parsed_powder["servings_per_container"] == 28.0
    assert parsed_powder["protein_g_per_100"] == 22.0
    assert parsed_powder["protein_g_per_serving"] == 5.5


def test_ocr_anomaly_guards_and_reconciliation():
    # 1. Garbage CJK / >100g protein (ID=186) -> must be rejected as None
    rep_186 = reparse_nutrients_from_raw_rows(
        [
            "100 g | 1porcion",
            "Proteinas | Grasas totales | 即792 | 4m77 | H. de C. disp. (g) | 8900",
        ],
        serving_size_value=140.0,
    )
    assert rep_186["protein_g_per_100"] is None
    assert rep_186["protein_g_per_serving"] is None

    # 2. Impossible >100g in col1 + valid col2 (ID=461: 732 | 1,4 for 30g serving -> 4.67 g/100g)
    rep_461 = reparse_nutrients_from_raw_rows(
        ["100g | 1Porcion", "Proteinas(g) | 732 | 1,4 | SUR | ?"],
        serving_size_value=30.0,
    )
    assert rep_461["protein_g_per_serving"] == 1.4
    assert rep_461["protein_g_per_100"] == 4.67

    # 3. Dropped decimal point in per-100 (ID=504: 32 | 4,3 for 140g serving -> 3.2 g/100g)
    rep_504 = reparse_nutrients_from_raw_rows(
        ["100g | g1porcion", "Proteinas | (g | 32 | 4,3"],
        serving_size_value=140.0,
    )
    assert rep_504["protein_g_per_100"] == 3.2
    assert rep_504["protein_g_per_serving"] == 4.3

    # 4. Unreadable col1 + valid col2 (ID=455: E | 9 for 200ml serving -> 4.5 g/100ml, 9 g/serving)
    rep_455 = reparse_nutrients_from_raw_rows(
        ["100ml | 1 Porcion", "Proteinas (g) | E | 9"],
        serving_size_value=200.0,
    )
    assert rep_455["protein_g_per_serving"] == 9.0
    assert rep_455["protein_g_per_100"] == 4.5

    # 5. 6 <-> 9 OCR digit confusion (ID=189: 9 | 12 for 200ml -> 6 | 12; ID=458: 25 | 9 for 24g -> 25 | 6)
    rep_189 = reparse_nutrients_from_raw_rows(
        ["100ml | 1 Porcion", "Proteinas (g) | 9 | 12"],
        serving_size_value=200.0,
    )
    assert rep_189["protein_g_per_100"] == 6.0
    assert rep_189["protein_g_per_serving"] == 12.0

    rep_458 = reparse_nutrients_from_raw_rows(
        ["100g | 1 Porcion", "Proteinas (g) | 25 | 9"],
        serving_size_value=24.0,
    )
    assert rep_458["protein_g_per_100"] == 25.0
    assert rep_458["protein_g_per_serving"] == 6.0

    # 6. Spaced decimal & apostrophe decimal ('3. 1 | 6.2', "6'6 | 2.5")
    rep_spaced = reparse_nutrients_from_raw_rows(
        ["100ml | 1 Porcion", "Proteinas (g) | 3. 1 | 6.2"],
        serving_size_value=200.0,
    )
    assert rep_spaced["protein_g_per_100"] == 3.1
    assert rep_spaced["protein_g_per_serving"] == 6.2

    rep_apos = reparse_nutrients_from_raw_rows(
        ["100g | 1 Porcion", "Proteinas (g) | 6'6 | 1.7"],
        serving_size_value=25.0,
    )
    assert rep_apos["protein_g_per_100"] == 6.6
    assert rep_apos["protein_g_per_serving"] == 1.7

    # When 6'6 disagrees with 2.5 for 25g (9.6 * 0.25 = 2.4 ~= 2.5), 6<->9 fixes 6.6 -> 9.6
    rep_apos_69 = reparse_nutrients_from_raw_rows(
        ["100g | 1 Porcion", "Proteinas (g) | 6'6 | 2.5"],
        serving_size_value=25.0,
    )
    assert rep_apos_69["protein_g_per_100"] == 9.6
    assert rep_apos_69["protein_g_per_serving"] == 2.5


def test_structured_nutrition_ignores_placeholder_headers_and_handles_extra_headers() -> None:
    from worker.nutrition_parser import parse_nutrition_from_structured

    # 1. Placeholder strings like "Por 100g" in cell values must NOT parse as 100.0 g protein
    nf_placeholder = {
        "headers": ["Valores medios", "Por cada 100g/ml"],
        "rows": [
            {"nutrient": "Energía (kCal)", "values": ["29,12"]},
            {"nutrient": "Proteínas (g)", "values": ["Por 100g"]},
            {"nutrient": "Hidratos de Carbono disponibles (g)", "values": ["7,23"]},
        ],
    }
    parsed = parse_nutrition_from_structured(nf_placeholder)
    assert parsed is not None
    assert parsed["energy_kcal_per_100"] == 29.12
    assert parsed["protein_g_per_100"] is None
    assert parsed["carbs_g_per_100"] == 7.23

    # 2. Extra/duplicate headers must still map val_list[0] -> per_100 and val_list[1] -> per_serving
    nf_dup_headers = {
        "headers": [
            "Valores medios",
            "Por cada 100g/ml",
            "Por cada 1 porción",
            "Valores medios",
            "Por cada 100g/ml",
            "Por cada 1 porción",
        ],
        "rows": [
            {"nutrient": "Energía (kCal)", "values": ["45", "90"]},
            {"nutrient": "Proteínas (g)", "values": ["3,20", "6,40"]},
        ],
        "serving_size_text": "1 vaso (200 ml)",
    }
    parsed_dup = parse_nutrition_from_structured(nf_dup_headers)
    assert parsed_dup is not None
    assert parsed_dup["energy_kcal_per_100"] == 45.0
    assert parsed_dup["energy_kcal_per_serving"] == 90.0
    assert parsed_dup["protein_g_per_100"] == 3.2
    assert parsed_dup["protein_g_per_serving"] == 6.4


def test_atwater_kcal_reconciliation_fixes_dropped_digit_in_per_100() -> None:
    # Real Lider OCR case (id=30): "Energia (kCal) | 8 | 130,2" for 155g serving
    # Macros (10.4g prot, 7.1g carbs, 1.5g fat) -> Atwater ~ 83.5 kcal/100g.
    # Must fix 8 -> 84.0 instead of corrupting 130.2 -> 13.02.
    rep = reparse_nutrients_from_raw_rows(
        [
            "Porcion: 1 Unidad (155 g)",
            "100g | 1 Porcion",
            "Energia (kCal) | 8 | 130,2",
            "Proteinas (g) | 10.4 | 16.1",
            "Grasas Totales (g) | 1,5 | 2,3",
            "H. de C. disponibles (g) | 7,1 | 11",
        ],
        serving_size_value=155.0,
    )
    assert rep["energy_kcal_per_100"] == 84.0
    assert rep["energy_kcal_per_serving"] == 130.2
    assert rep["protein_g_per_100"] == 10.4


def test_pack_x2_net_content_and_dropped_decimal_in_protein_97() -> None:
    from parsers import parse_net_content
    from worker.nutrition_parser import parse_nutrition_from_structured

    val, unit = parse_net_content("Pack X2 Bolsas Saborizante Para Leche Milo Activ go 1000g")
    assert (val, unit) == (2000.0, "g")
    assert parse_net_content("Pack 6 un. Yogurt Batido Soprole Frutilla 115 g") == (690.0, "g")
    assert parse_net_content("Multipack 12 un. Yogurt Probiótico Chamyto Frutilla 80 ml") == (960.0, "ml")
    assert parse_net_content("Pack 18 un. Bebida Láctea Chamyto 80 ml") == (1440.0, "ml")
    assert parse_net_content("Helado Mega Mini Frambuesa Multipack 60 ml 5 un.") == (300.0, "ml")
    assert parse_net_content("Helado Centella Tres Sabores Multipack 52 g 21 un.") == (1092.0, "g")
    assert parse_net_content("Tripack Salmón en Agua 50 g drenado 3 un.") == (150.0, "g")
    assert parse_net_content("Yoghurt Batido Yoghito Sabor Frutilla Pack 6 Caja 690 gr") == (690.0, "g")
    assert parse_net_content("Pack 12 un. Crema de Leche Colun Sin Tapa 1 L") == (12000.0, "ml")
    assert parse_net_content("Cultivo Láctico 5 Sachet 1 G") == (5.0, "g")
    # Non-pack items with total weight + trailing unit count must NOT multiply
    assert parse_net_content("Pan Pita Spagnolia Integral 300 g 8 un.") == (300.0, "g")
    assert parse_net_content("Salchicha Pavo PF 250 g 5 un.") == (250.0, "g")
    assert parse_net_content("Pan Parrillero Castaño 330 g 12 un.") == (330.0, "g")
    # Granel / bulk items without weight in name derive net content from price_current / unit_price
    assert parse_net_content("Queso Mantecoso Río Bueno Trozo Granel", "$10.360 x kg", price_current=1036) == (100.0, "g")
    assert parse_net_content("Queso Gauda Colun Laminado Granel", "$14.260 x kg", price_current=1426) == (100.0, "g")

    nf = parse_nutrition_from_structured(
        {
            "serving_size_text": "14 g",
            "base_unit": "g",
            "energy_kcal_per_100": 367.0,
            "protein_g_per_100": 97.0,
            "carbs_g_per_100": 65.3,
            "total_fat_g_per_100": 7.5,
        }
    )
    assert nf is not None
    assert nf["protein_g_per_100"] == 9.7
    assert nf["protein_g_per_serving"] == 1.36


def test_physical_guardrails_reject_garbled_cheese_12673_and_impossible_package_protein() -> None:
    from worker.nutrition_parser import (
        parse_nutrition_from_structured,
        score_nutrition_candidate,
        validate_nutrition_physics,
    )

    # 1. Garbled OCR like id=12673 (missing both energy_kcal_per_100 and serving_size_value)
    garbled = {
        "confidence": 0.905,
        "serving_size_value": None,
        "energy_kcal_per_100": None,
        "protein_g_per_100": 28.0,
        "protein_g_per_serving": 5.46,
        "keyword_hits": 5,
    }
    ok, reasons = validate_nutrition_physics(garbled)
    assert not ok
    assert "missing_energy_and_serving" in reasons

    # 2. "100g1p0con" must NOT parse as servings_per_container=100,
    # and compute_protein_economics must NEVER return total_protein > net_content_value
    nf_srv = parse_nutrition_from_structured(
        {
            "rows": [
                {"nutrient": "Porciones por envase", "values": ["100g1p0con"]},
                {"nutrient": "Proteínas (g)", "values": ["28"]},
            ]
        }
    )
    assert nf_srv is not None
    assert nf_srv["servings_per_container"] is None

    tot_bad, clp_bad = compute_protein_economics(
        protein_g_per_100=None,
        net_content_value=200.0,
        price_current=6990,
        protein_g_per_serving=5.46,
        servings_per_container=100.0,
        net_content_unit="g",
    )
    assert (tot_bad, clp_bad) == (None, None)

    # 3. Candidate scoring prefers physically valid Pass 2 over invalid Pass 1
    valid_pass2 = {
        "confidence": 0.92,
        "serving_size_value": 140.0,
        "energy_kcal_per_100": 81.0,
        "protein_g_per_100": 7.2,
        "carbs_g_per_100": 8.8,
        "total_fat_g_per_100": 1.9,
        "keyword_hits": 7,
    }
    assert score_nutrition_candidate(valid_pass2) > score_nutrition_candidate(garbled)


def test_powder_prepared_in_milk_prefers_gram_serving_and_ignores_milk_column() -> None:
    def _box(x0: float, y0: float, x1: float, text: str) -> tuple[list[list[float]], str, float]:
        return ([[x0, y0], [x1, y0], [x1, y0 + 18], [x0, y0 + 18]], text, 0.98)

    raw_ocr = [
        _box(50, 20, 300, "TABLA NUTRICIONAL"),
        _box(50, 50, 420, "Porcion: 1 vaso (210 ml) (2 cucharaditas semi colmadas"),
        _box(50, 75, 360, "(14g) en 200ml de leche descremada)."),
        _box(50, 100, 250, "Porciones por envase: 21"),
        _box(240, 130, 300, "100g"),
        _box(330, 130, 410, "Porcion"),
        _box(430, 130, 620, "MILO (14g) + 200ml de leche descremada"),
        _box(50, 160, 180, "Energia (kcal)"),
        _box(250, 160, 290, "367"),
        _box(350, 160, 390, "51"),
        _box(490, 160, 530, "120"),
        _box(50, 190, 180, "Proteinas (g)"),
        _box(250, 190, 290, "9,7"),
        _box(350, 190, 390, "1,4"),
        _box(490, 190, 530, "8,2"),
        _box(50, 220, 180, "Grasas Totales (g)"),
        _box(250, 220, 290, "7,5"),
        _box(350, 220, 390, "1,0"),
        _box(490, 220, 530, "1,2"),
        _box(50, 250, 180, "H. de C. disp. (g)"),
        _box(250, 250, 290, "65,3"),
        _box(350, 250, 390, "9,1"),
        _box(490, 250, 530, "19,3"),
        _box(50, 280, 180, "Azucares Totales (g)"),
        _box(250, 280, 290, "46,2"),
        _box(350, 280, 390, "6,5"),
        _box(490, 280, 530, "16,6"),
        _box(50, 310, 180, "Sodio (mg)"),
        _box(250, 310, 290, "219"),
        _box(350, 310, 390, "31"),
        _box(490, 310, 530, "116"),
    ]

    parsed = parse_nutrition_from_ocr(raw_ocr)
    assert parsed is not None
    assert parsed["serving_size_value"] == 14.0
    assert parsed["serving_size_unit"] == "g"
    assert parsed["base_unit"] == "g"
    assert parsed["energy_kcal_per_100"] == 367.0
    assert parsed["energy_kcal_per_serving"] == 51.0
    assert parsed["protein_g_per_100"] == 9.7
    assert parsed["protein_g_per_serving"] == 1.4
    assert parsed["carbs_g_per_serving"] == 9.1
