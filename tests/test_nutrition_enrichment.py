"""Tests for Step 1 nutritional enrichment, LEGO taxonomy, clinical flags, and meal templates."""

from __future__ import annotations

from worker.meal_templates_seed import CHILEAN_MEAL_TEMPLATES, validate_meal_templates
from worker.nutrition_enrichment import (
    LEGO_VOCABULARY,
    classify_ingredient_lego,
    detect_allergens,
    evaluate_product_culinary_profile,
    extract_extra_nutrients_from_raw_table,
    is_sodium_unit_suspect,
)


def test_extract_extra_nutrients_from_html_structured() -> None:
    raw_table = {
        "raw_rows": [
            "Energía (kCal) | 510",
            "Proteínas (g) | 10,20",
            "Grasas trans (g) | 0,08",
            "Colesterol (mg) | 4,6",
            "Fibra (g) | 4,1",
            "Sodio (mg) | 286",
        ]
    }
    ext = extract_extra_nutrients_from_raw_table(raw_table)
    assert ext.fiber_g_per_100 == 4.1
    assert ext.trans_fat_g_per_100 == 0.08
    assert ext.cholesterol_mg_per_100 == 4.6


def test_extract_extra_nutrients_from_noisy_ocr() -> None:
    raw_table = {
        "raw_rows": [
            "100ml | 1 Porcion",
            "Grasas trans (g) | 0. 3 | 0. 1",
            "Colesterol (mg) | 12 | 24",
            "Fibra dietaria (g) | 5.5 | 1.1",
            "Fibra soluble (g) | 1.2 | 0.3",
        ]
    }
    ext = extract_extra_nutrients_from_raw_table(raw_table)
    assert ext.fiber_g_per_100 == 5.5
    assert ext.trans_fat_g_per_100 == 0.3
    assert ext.cholesterol_mg_per_100 == 12.0


def test_sodium_unit_suspect_catches_aged_cheese_ocr_bug() -> None:
    # Real bug discovered in production: Queso Edam 1.11 mg & Parmesano 1.25 mg (grams parsed as mg)
    edam = evaluate_product_culinary_profile(
        name="Queso Edam Tradicional 200 g",
        category_slug="quesos-y-fiambres",
        energy_kcal_per_100=318.0,
        protein_g_per_100=26.0,
        saturated_fat_g_per_100=16.0,
        sodium_mg_per_100=1.11,
    )
    assert edam.ingredient_key == "queso_maduro"
    assert edam.diet_flags["sodium_unit_suspect"] is True
    assert edam.diet_flags["hypertension_safe"] is False

    # Ricotta naturally has low sodium (~39.8 mg/100g) and should remain valid & safe
    ricotta = evaluate_product_culinary_profile(
        name="Queso Ricotta Villa Baviera Envasado Pote 500 g",
        category_slug="quesos-y-fiambres",
        energy_kcal_per_100=77.4,
        protein_g_per_100=17.0,
        saturated_fat_g_per_100=0.39,
        sugars_g_per_100=1.99,
        sodium_mg_per_100=39.8,
    )
    assert ricotta.ingredient_key == "ricotta"
    assert ricotta.diet_flags["sodium_unit_suspect"] is False
    assert ricotta.diet_flags["hypertension_safe"] is True
    assert is_sodium_unit_suspect("Queso Gauda Sin Sal 200 g", "queso_maduro", 15.0) is False


def test_lego_classification_rejects_false_positives() -> None:
    # Real edge cases discovered during production test
    assert classify_ingredient_lego("Levadura Seca Collico 125 g", "despensa") is None
    assert classify_ingredient_lego("Levadura Manare Nutricional 100 g", "despensa") is None
    assert classify_ingredient_lego("Langosta Juan Fernández un.", "carnes-y-aves") is None
    assert classify_ingredient_lego("Snack Gatito Churu Pollo 56 g", "carnes-y-aves") is None
    assert classify_ingredient_lego("Galletas de Avena con Chips 150 g", "snacks-y-dulces") is None
    assert classify_ingredient_lego("Pasta de Maní Mantecol Barra 41 g", "snacks-y-dulces") is None
    assert classify_ingredient_lego("Compota Plátano, Arándano y Avena 90 g", "despensa") is None
    assert classify_ingredient_lego("Ajo Picado Gourmet en Aceite de Oliva 200 g", "despensa") is None
    assert classify_ingredient_lego("Mango Deshidratado Lonja 400 g", "frutas-y-verduras") is None
    assert classify_ingredient_lego("Proteína de Soya XL Gourmet 180 g", "proteinas-y-suplementos") == "soya_texturizada"

    # Pasta al huevo must map to fideos, NOT huevo
    assert classify_ingredient_lego("Espirales Talliani Al Huevo 400 g", "despensa") == "fideos"
    # Real eggs map to huevo
    assert classify_ingredient_lego("Huevos Santa Marta Blanco 12 un.", "huevos") == "huevo"
    # Clean staples map accurately
    assert classify_ingredient_lego("Filetillos de Pechuga de Pollo Ariztía 830 g", "carnes-y-aves") == "pechuga_pollo"
    assert classify_ingredient_lego("Avena Quaker Tradicional 700 g", "cereales-y-avena") == "avena"
    assert classify_ingredient_lego("Pack 3 un. Atún Lomitos en Agua Light 52 g", "pescados-y-mariscos") == "atun_agua"
    assert classify_ingredient_lego("Lentejas Iansa Agro 4 mm 1 kg", "despensa") == "lentejas"
    assert classify_ingredient_lego("Pan Molde Fuchs Multigrano 620 g", "panaderia-y-pasteleria") == "pan_integral"


def test_health_score_prefers_whole_foods_over_processed_cheese_and_deli() -> None:
    milk = evaluate_product_culinary_profile(
        name="Leche Descremada Colun 1 L",
        category_slug="lacteos",
        ingredients="Leche descremada de vaca, vitamina D3.",
        energy_kcal_per_100=33.0,
        protein_g_per_100=3.3,
        saturated_fat_g_per_100=0.1,
        sugars_g_per_100=4.8,
        sodium_mg_per_100=45.0,
        protein_quality_tier="high",
    )
    egg = evaluate_product_culinary_profile(
        name="Huevos Blancos Primera 12 un.",
        category_slug="huevos",
        ingredients="Huevo fresco de gallina.",
        energy_kcal_per_100=143.0,
        protein_g_per_100=12.6,
        saturated_fat_g_per_100=3.1,
        sugars_g_per_100=0.4,
        sodium_mg_per_100=140.0,
        protein_quality_tier="high",
    )
    sliced_cheese = evaluate_product_culinary_profile(
        name="Queso Gauda Laminado 250 g",
        category_slug="quesos-y-fiambres",
        ingredients="Leche pasteurizada, sal, cloruro de calcio, cultivos lácteos, sorbato de potasio.",
        energy_kcal_per_100=356.0,
        protein_g_per_100=23.0,
        saturated_fat_g_per_100=17.5,
        sugars_g_per_100=0.5,
        sodium_mg_per_100=810.0,
        protein_quality_tier="high",
    )
    ham = evaluate_product_culinary_profile(
        name="Jamón Acaramelado de Pavo 200 g",
        category_slug="quesos-y-fiambres",
        ingredients="Carne de pavo, agua, sal, azúcar, polifosfato de sodio, nitrito de sodio, carragenina.",
        energy_kcal_per_100=115.0,
        protein_g_per_100=15.0,
        saturated_fat_g_per_100=1.2,
        sugars_g_per_100=3.5,
        sodium_mg_per_100=980.0,
        protein_quality_tier="medium",
    )

    assert milk.diet_flags["hypertension_safe"] is True
    assert egg.diet_flags["hypertension_safe"] is True
    assert sliced_cheese.diet_flags["hypertension_safe"] is False
    assert ham.diet_flags["hypertension_safe"] is False

    assert milk.health_score is not None and sliced_cheese.health_score is not None
    assert egg.health_score is not None and ham.health_score is not None
    assert milk.health_score > sliced_cheese.health_score + 20
    assert egg.health_score > sliced_cheese.health_score + 20
    assert egg.health_score > ham.health_score + 20


def test_detect_allergens_respects_free_from_claims() -> None:
    assert "gluten" not in detect_allergens("Avena Sin Gluten 400 g", "Avena integral libre de gluten")
    assert "gluten" in detect_allergens("Pan Integral", "Harina de trigo integral, agua, sal")
    assert "lactosa" not in detect_allergens("Queso Fresco Sin Lactosa 400 g", "Leche pasteurizada sin lactosa, lactasa")
    assert "lactosa" in detect_allergens("Yogurt Griego Natural", "Leche descremada, cultivos lácteos")
    assert "soya" in detect_allergens("Tofu Firme Vegetal 300 g", "Agua, porotos de soya, sulfato de calcio")


def test_chilean_meal_templates_are_valid_and_cover_all_occasions() -> None:
    assert validate_meal_templates(CHILEAN_MEAL_TEMPLATES) == []
    occasions = {t["occasion"] for t in CHILEAN_MEAL_TEMPLATES}
    assert occasions == {"desayuno", "colacion", "almuerzo", "once_cena"}
    assert len(CHILEAN_MEAL_TEMPLATES) == 22
    # Multi-occasion LEGO check: huevo works across desayuno, almuerzo, once_cena
    assert set(LEGO_VOCABULARY["huevo"].meal_occasions) == {"desayuno", "almuerzo", "once_cena"}
