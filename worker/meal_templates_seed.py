"""Idempotent seed for culturally coherent Chilean meal templates using LEGO ingredient keys."""

from __future__ import annotations

import json
import logging
from typing import Any

from worker.nutrition_enrichment import LEGO_VOCABULARY

logger = logging.getLogger("worker.meal_templates_seed")

CHILEAN_MEAL_TEMPLATES: list[dict[str, Any]] = [
    # =========================================================================
    # DESAYUNOS (6) — tope hipertensión: <= 450 mg sodio
    # =========================================================================
    {
        "slug": "desayuno_avena_yogur_semillas",
        "name": "Bowl de avena con yogur natural y semillas/fruta",
        "occasion": "desayuno",
        "base_type": "avena",
        "prep_time_min": 5,
        "sodium_cap_mg": 450,
        "tags": ["rapido", "sin_coccion", "vegetariano", "alto_en_fibra"],
        "slots": [
            {"role": "carbohidrato", "ingredient_keys": ["avena"], "grams_default": 55, "grams_min": 35, "grams_max": 80, "required": True},
            {"role": "lacteo_proteico", "ingredient_keys": ["yogur_griego_natural", "yogur_proteico_natural", "yogur_natural"], "grams_default": 180, "grams_min": 140, "grams_max": 250, "required": True},
            {"role": "topping", "ingredient_keys": ["semillas", "frutos_secos_naturales", "frutos_rojos", "fruta_fresca"], "grams_default": 20, "grams_min": 10, "grams_max": 40, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "desayuno_avena_leche_fruta",
        "name": "Porridge de avena con leche y fruta o semillas",
        "occasion": "desayuno",
        "base_type": "avena",
        "prep_time_min": 8,
        "sodium_cap_mg": 450,
        "tags": ["tibio", "economico", "vegetariano"],
        "slots": [
            {"role": "carbohidrato", "ingredient_keys": ["avena"], "grams_default": 60, "grams_min": 40, "grams_max": 85, "required": True},
            {"role": "lacteo", "ingredient_keys": ["leche_descremada", "leche_semidescremada", "bebida_vegetal_sin_azucar"], "grams_default": 220, "grams_min": 180, "grams_max": 300, "required": True},
            {"role": "topping", "ingredient_keys": ["semillas", "mantequilla_mani", "frutos_rojos", "fruta_fresca"], "grams_default": 20, "grams_min": 10, "grams_max": 35, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "desayuno_pan_huevo_lacteo",
        "name": "Pan integral con huevo y vaso de leche o yogur",
        "occasion": "desayuno",
        "base_type": "pan",
        "prep_time_min": 10,
        "sodium_cap_mg": 450,
        "tags": ["clasico_chile", "alto_en_proteina"],
        "slots": [
            {"role": "pan", "ingredient_keys": ["pan_integral", "pan_pita", "pan_molde"], "grams_default": 65, "grams_min": 45, "grams_max": 95, "required": True},
            {"role": "proteina", "ingredient_keys": ["huevo"], "grams_default": 110, "grams_min": 55, "grams_max": 165, "required": True},
            {"role": "lacteo", "ingredient_keys": ["leche_descremada", "leche_semidescremada", "yogur_natural", "bebida_vegetal_sin_azucar"], "grams_default": 200, "grams_min": 150, "grams_max": 250, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "desayuno_pan_ricotta_quesillo",
        "name": "Tostadas integrales con ricotta o quesillo y tomate",
        "occasion": "desayuno",
        "base_type": "pan",
        "prep_time_min": 5,
        "sodium_cap_mg": 450,
        "tags": ["clasico_chile", "rapido", "vegetariano", "bajo_en_sodio"],
        "slots": [
            {"role": "pan", "ingredient_keys": ["pan_integral", "pan_pita", "pan_molde"], "grams_default": 70, "grams_min": 50, "grams_max": 100, "required": True},
            {"role": "untable_proteico", "ingredient_keys": ["ricotta", "quesillo", "queso_fresco"], "grams_default": 90, "grams_min": 60, "grams_max": 130, "required": True},
            {"role": "acompanamiento", "ingredient_keys": ["tomate", "palta", "semillas"], "grams_default": 50, "grams_min": 20, "grams_max": 100, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "desayuno_pan_palta_huevo",
        "name": "Pan integral con palta y huevo",
        "occasion": "desayuno",
        "base_type": "pan",
        "prep_time_min": 8,
        "sodium_cap_mg": 450,
        "tags": ["clasico_chile", "grasas_saludables"],
        "slots": [
            {"role": "pan", "ingredient_keys": ["pan_integral", "pan_pita"], "grams_default": 65, "grams_min": 45, "grams_max": 95, "required": True},
            {"role": "grasa_saludable", "ingredient_keys": ["palta"], "grams_default": 60, "grams_min": 40, "grams_max": 90, "required": True},
            {"role": "proteina", "ingredient_keys": ["huevo", "ricotta", "quesillo"], "grams_default": 100, "grams_min": 55, "grams_max": 150, "required": True},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "desayuno_omelette_espinaca_pan",
        "name": "Omelette de huevos con espinaca y pan integral",
        "occasion": "desayuno",
        "base_type": "huevos",
        "prep_time_min": 12,
        "sodium_cap_mg": 450,
        "tags": ["alto_en_proteina", "saciante"],
        "slots": [
            {"role": "proteina", "ingredient_keys": ["huevo"], "grams_default": 150, "grams_min": 110, "grams_max": 200, "required": True},
            {"role": "verdura", "ingredient_keys": ["espinaca", "tomate"], "grams_default": 60, "grams_min": 40, "grams_max": 100, "required": True},
            {"role": "pan", "ingredient_keys": ["pan_integral", "pan_pita"], "grams_default": 55, "grams_min": 40, "grams_max": 85, "required": False},
        ],
        "compatibility_rules": [],
    },
    # =========================================================================
    # COLACIONES / BREAK (4) — tope hipertensión: <= 200 mg sodio
    # =========================================================================
    {
        "slug": "colacion_yogur_proteico",
        "name": "Yogur griego o proteico natural",
        "occasion": "colacion",
        "base_type": "yogur",
        "prep_time_min": 1,
        "sodium_cap_mg": 200,
        "tags": ["oficina", "sin_coccion", "alto_en_proteina"],
        "slots": [
            {"role": "lacteo_proteico", "ingredient_keys": ["yogur_proteico_natural", "yogur_griego_natural", "yogur_natural"], "grams_default": 155, "grams_min": 125, "grams_max": 200, "required": True},
            {"role": "topping", "ingredient_keys": ["semillas", "frutos_rojos", "frutos_secos_naturales"], "grams_default": 15, "grams_min": 10, "grams_max": 25, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "colacion_frutos_secos_fruta",
        "name": "Frutos secos naturales o semillas con fruta",
        "occasion": "colacion",
        "base_type": "snack_natural",
        "prep_time_min": 1,
        "sodium_cap_mg": 200,
        "tags": ["oficina", "sin_coccion", "vegano", "sin_lactosa"],
        "slots": [
            {"role": "grasa_saludable", "ingredient_keys": ["frutos_secos_naturales", "semillas"], "grams_default": 25, "grams_min": 15, "grams_max": 40, "required": True},
            {"role": "fruta", "ingredient_keys": ["fruta_fresca", "frutos_rojos"], "grams_default": 120, "grams_min": 80, "grams_max": 180, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "colacion_batido_proteina_leche",
        "name": "Batido de proteína con leche o bebida vegetal",
        "occasion": "colacion",
        "base_type": "batido",
        "prep_time_min": 2,
        "sodium_cap_mg": 200,
        "tags": ["rapido", "alto_en_proteina", "post_entreno"],
        "slots": [
            {"role": "proteina", "ingredient_keys": ["proteina_polvo"], "grams_default": 30, "grams_min": 25, "grams_max": 40, "required": True},
            {"role": "liquido", "ingredient_keys": ["leche_descremada", "bebida_vegetal_sin_azucar"], "grams_default": 250, "grams_min": 200, "grams_max": 300, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "colacion_ricotta_avena",
        "name": "Ricotta con semillas o avena",
        "occasion": "colacion",
        "base_type": "lacteo",
        "prep_time_min": 3,
        "sodium_cap_mg": 200,
        "tags": ["oficina", "bajo_en_sodio", "alto_en_proteina"],
        "slots": [
            {"role": "lacteo_proteico", "ingredient_keys": ["ricotta"], "grams_default": 100, "grams_min": 70, "grams_max": 150, "required": True},
            {"role": "acompanamiento", "ingredient_keys": ["semillas", "avena", "frutos_rojos"], "grams_default": 20, "grams_min": 10, "grams_max": 35, "required": False},
        ],
        "compatibility_rules": [],
    },
    # =========================================================================
    # ALMUERZOS (7) — tope hipertensión: <= 650 mg sodio
    # =========================================================================
    {
        "slug": "almuerzo_pollo_arroz_verdura",
        "name": "Pollo o pavo a la plancha con carbohidrato y verdura",
        "occasion": "almuerzo",
        "base_type": "plato_proteina",
        "prep_time_min": 25,
        "sodium_cap_mg": 650,
        "tags": ["clasico_chile", "alto_en_proteina", "economico"],
        "slots": [
            {"role": "proteina", "ingredient_keys": ["pechuga_pollo", "pavo_magro", "pollo_otro"], "grams_default": 170, "grams_min": 130, "grams_max": 230, "required": True},
            {"role": "carbohidrato", "ingredient_keys": ["arroz", "arroz_integral", "quinoa", "fideos", "papa"], "grams_default": 75, "grams_min": 50, "grams_max": 110, "required": True},
            {"role": "verdura", "ingredient_keys": ["brocoli", "ensalada_mixta", "porotos_verdes", "verdura_congelada", "espinaca"], "grams_default": 150, "grams_min": 100, "grams_max": 250, "required": True},
            {"role": "grasa_saludable", "ingredient_keys": ["aceite_oliva", "palta"], "grams_default": 10, "grams_min": 5, "grams_max": 20, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "almuerzo_legumbres_clasico",
        "name": "Guiso de legumbres chileno con arroz y ensalada",
        "occasion": "almuerzo",
        "base_type": "legumbres",
        "prep_time_min": 35,
        "sodium_cap_mg": 650,
        "tags": ["clasico_chile", "economico", "vegano", "alto_en_fibra", "bajo_en_sodio"],
        "slots": [
            {"role": "legumbre", "ingredient_keys": ["lentejas", "garbanzos", "porotos", "arvejas_secas"], "grams_default": 90, "grams_min": 70, "grams_max": 120, "required": True},
            {"role": "cereal_complemento", "ingredient_keys": ["arroz", "arroz_integral", "quinoa"], "grams_default": 40, "grams_min": 25, "grams_max": 60, "required": False},
            {"role": "verdura", "ingredient_keys": ["ensalada_mixta", "brocoli", "tomate", "verdura_congelada"], "grams_default": 150, "grams_min": 100, "grams_max": 220, "required": True},
            {"role": "proteina_extra", "ingredient_keys": ["huevo", "pechuga_pollo"], "grams_default": 90, "grams_min": 55, "grams_max": 140, "required": False},
        ],
        "compatibility_rules": [
            {
                "if_slot_in": {"role": "legumbre", "keys": ["lentejas", "garbanzos", "porotos", "arvejas_secas"]},
                "excludes": {"role": "cereal_complemento", "keys": ["fideos", "papa"]},
                "note": "Legumbres ya aportan carbohidratos complejos; se limita complemento a cereal chico.",
            }
        ],
    },
    {
        "slug": "almuerzo_pescado_acompanamiento",
        "name": "Pescado al horno o plancha con acompañamiento y verdura",
        "occasion": "almuerzo",
        "base_type": "plato_proteina",
        "prep_time_min": 25,
        "sodium_cap_mg": 650,
        "tags": ["cardiosaludable", "omega3", "alto_en_proteina"],
        "slots": [
            {"role": "proteina", "ingredient_keys": ["pescado_blanco", "salmon", "jurel"], "grams_default": 170, "grams_min": 130, "grams_max": 220, "required": True},
            {"role": "carbohidrato", "ingredient_keys": ["arroz", "arroz_integral", "quinoa", "papa"], "grams_default": 75, "grams_min": 50, "grams_max": 110, "required": True},
            {"role": "verdura", "ingredient_keys": ["brocoli", "ensalada_mixta", "porotos_verdes", "espinaca", "verdura_congelada"], "grams_default": 160, "grams_min": 100, "grams_max": 250, "required": True},
        ],
        "compatibility_rules": [
            {
                "if_slot_in": {"role": "proteina", "keys": ["salmon", "jurel"]},
                "note": "Pescado azul ya aporta grasas saludables; no requiere grasa extra.",
            }
        ],
    },
    {
        "slug": "almuerzo_vacuno_magro_verduras",
        "name": "Vacuno o cerdo magro con arroz/papa y verduras",
        "occasion": "almuerzo",
        "base_type": "plato_proteina",
        "prep_time_min": 30,
        "sodium_cap_mg": 650,
        "tags": ["clasico_chile", "alto_en_proteina", "alto_en_hierro"],
        "slots": [
            {"role": "proteina", "ingredient_keys": ["vacuno_magro", "cerdo_magro"], "grams_default": 160, "grams_min": 120, "grams_max": 210, "required": True},
            {"role": "carbohidrato", "ingredient_keys": ["arroz", "arroz_integral", "papa", "quinoa"], "grams_default": 75, "grams_min": 50, "grams_max": 110, "required": True},
            {"role": "verdura", "ingredient_keys": ["brocoli", "porotos_verdes", "ensalada_mixta", "verdura_congelada"], "grams_default": 160, "grams_min": 100, "grams_max": 240, "required": True},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "almuerzo_atun_arroz_ensalada",
        "name": "Bowl frío o tibio de atún al agua con arroz y ensalada",
        "occasion": "almuerzo",
        "base_type": "bowl_rapido",
        "prep_time_min": 10,
        "sodium_cap_mg": 650,
        "tags": ["rapido", "economico", "oficina", "alto_en_proteina"],
        "slots": [
            {"role": "proteina", "ingredient_keys": ["atun_agua", "jurel"], "grams_default": 110, "grams_min": 80, "grams_max": 160, "required": True},
            {"role": "carbohidrato", "ingredient_keys": ["arroz", "arroz_integral", "quinoa", "fideos"], "grams_default": 75, "grams_min": 50, "grams_max": 110, "required": True},
            {"role": "verdura", "ingredient_keys": ["ensalada_mixta", "tomate", "verdura_congelada", "brocoli"], "grams_default": 150, "grams_min": 100, "grams_max": 240, "required": True},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "almuerzo_vegetariano_tofu_soya",
        "name": "Salteado vegetal de tofu, soya o edamame con grano y verduras",
        "occasion": "almuerzo",
        "base_type": "salteado_vegetal",
        "prep_time_min": 20,
        "sodium_cap_mg": 650,
        "tags": ["vegetariano", "vegano", "sin_lactosa", "bajo_en_sodio"],
        "slots": [
            {"role": "proteina", "ingredient_keys": ["tofu", "soya_texturizada", "edamame"], "grams_default": 140, "grams_min": 90, "grams_max": 200, "required": True},
            {"role": "carbohidrato", "ingredient_keys": ["arroz_integral", "arroz", "quinoa", "fideos"], "grams_default": 75, "grams_min": 50, "grams_max": 105, "required": True},
            {"role": "verdura", "ingredient_keys": ["brocoli", "espinaca", "verdura_congelada", "porotos_verdes"], "grams_default": 160, "grams_min": 110, "grams_max": 250, "required": True},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "almuerzo_fideos_pollo_verduras",
        "name": "Pasta con pollo o atún y verduras salteadas",
        "occasion": "almuerzo",
        "base_type": "pasta",
        "prep_time_min": 20,
        "sodium_cap_mg": 650,
        "tags": ["clasico_chile", "economico"],
        "slots": [
            {"role": "carbohidrato", "ingredient_keys": ["fideos"], "grams_default": 80, "grams_min": 60, "grams_max": 110, "required": True},
            {"role": "proteina", "ingredient_keys": ["pechuga_pollo", "pavo_magro", "atun_agua", "soya_texturizada"], "grams_default": 140, "grams_min": 100, "grams_max": 200, "required": True},
            {"role": "verdura", "ingredient_keys": ["brocoli", "espinaca", "tomate", "verdura_congelada"], "grams_default": 140, "grams_min": 90, "grams_max": 220, "required": True},
        ],
        "compatibility_rules": [],
    },
    # =========================================================================
    # ONCES / CENAS (5) — tope hipertensión: <= 500 mg sodio
    # =========================================================================
    {
        "slug": "once_pan_ricotta_atun_ensalada",
        "name": "Tostadas integrales con ricotta o atún al agua y ensalada",
        "occasion": "once_cena",
        "base_type": "pan",
        "prep_time_min": 8,
        "sodium_cap_mg": 500,
        "tags": ["clasico_chile", "rapido", "alto_en_proteina"],
        "slots": [
            {"role": "pan", "ingredient_keys": ["pan_integral", "pan_pita", "pan_molde"], "grams_default": 75, "grams_min": 50, "grams_max": 100, "required": True},
            {"role": "proteina", "ingredient_keys": ["ricotta", "atun_agua", "quesillo", "huevo"], "grams_default": 100, "grams_min": 60, "grams_max": 140, "required": True},
            {"role": "verdura", "ingredient_keys": ["ensalada_mixta", "tomate", "espinaca"], "grams_default": 120, "grams_min": 80, "grams_max": 200, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "cena_wrap_pollo_verduras",
        "name": "Wrap o pita relleno de pollo/atún y verduras",
        "occasion": "once_cena",
        "base_type": "wrap",
        "prep_time_min": 12,
        "sodium_cap_mg": 500,
        "tags": ["rapido", "alto_en_proteina"],
        "slots": [
            {"role": "base", "ingredient_keys": ["tortilla_wrap", "pan_pita"], "grams_default": 65, "grams_min": 45, "grams_max": 90, "required": True},
            {"role": "proteina", "ingredient_keys": ["pechuga_pollo", "pavo_magro", "atun_agua", "huevo", "tofu"], "grams_default": 120, "grams_min": 90, "grams_max": 170, "required": True},
            {"role": "verdura", "ingredient_keys": ["ensalada_mixta", "tomate", "espinaca", "palta"], "grams_default": 100, "grams_min": 60, "grams_max": 160, "required": True},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "cena_ensalada_proteica",
        "name": "Ensalada completa con proteína magra y semillas",
        "occasion": "once_cena",
        "base_type": "ensalada_proteica",
        "prep_time_min": 12,
        "sodium_cap_mg": 500,
        "tags": ["liviano", "bajo_en_carbohidratos", "alto_en_proteina"],
        "slots": [
            {"role": "verdura", "ingredient_keys": ["ensalada_mixta", "brocoli", "espinaca", "verdura_congelada"], "grams_default": 200, "grams_min": 140, "grams_max": 300, "required": True},
            {"role": "proteina", "ingredient_keys": ["pechuga_pollo", "atun_agua", "huevo", "pescado_blanco", "tofu", "mariscos"], "grams_default": 140, "grams_min": 100, "grams_max": 200, "required": True},
            {"role": "grasa_saludable", "ingredient_keys": ["semillas", "palta", "aceite_oliva"], "grams_default": 15, "grams_min": 10, "grams_max": 30, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "cena_huevos_verduras_salteadas",
        "name": "Revuelto o tortilla de huevos con verduras",
        "occasion": "once_cena",
        "base_type": "huevos",
        "prep_time_min": 12,
        "sodium_cap_mg": 500,
        "tags": ["economico", "rapido", "vegetariano", "sin_gluten"],
        "slots": [
            {"role": "proteina", "ingredient_keys": ["huevo"], "grams_default": 150, "grams_min": 110, "grams_max": 210, "required": True},
            {"role": "verdura", "ingredient_keys": ["espinaca", "brocoli", "verdura_congelada", "tomate"], "grams_default": 150, "grams_min": 100, "grams_max": 220, "required": True},
            {"role": "acompanamiento", "ingredient_keys": ["pan_integral", "papa", "arroz"], "grams_default": 55, "grams_min": 40, "grams_max": 85, "required": False},
        ],
        "compatibility_rules": [],
    },
    {
        "slug": "once_yogur_avena_liviana",
        "name": "Once liviana de yogur proteico con avena y fruta",
        "occasion": "once_cena",
        "base_type": "yogur",
        "prep_time_min": 5,
        "sodium_cap_mg": 500,
        "tags": ["rapido", "sin_coccion", "vegetariano", "bajo_en_sodio"],
        "slots": [
            {"role": "lacteo_proteico", "ingredient_keys": ["yogur_griego_natural", "yogur_proteico_natural", "ricotta"], "grams_default": 180, "grams_min": 140, "grams_max": 240, "required": True},
            {"role": "carbohidrato", "ingredient_keys": ["avena"], "grams_default": 40, "grams_min": 25, "grams_max": 60, "required": True},
            {"role": "topping", "ingredient_keys": ["frutos_rojos", "fruta_fresca", "semillas"], "grams_default": 25, "grams_min": 15, "grams_max": 60, "required": False},
        ],
        "compatibility_rules": [],
    },
]


def validate_meal_templates(templates: list[dict[str, Any]] | None = None) -> list[str]:
    """Validate that every template's slots reference known LEGO_VOCABULARY keys."""
    items = templates if templates is not None else CHILEAN_MEAL_TEMPLATES
    errors: list[str] = []
    seen_slugs: set[str] = set()
    valid_occasions = {"desayuno", "colacion", "almuerzo", "once_cena"}

    for tpl in items:
        slug = tpl.get("slug")
        if not slug or slug in seen_slugs:
            errors.append(f"Duplicate or empty slug: {slug!r}")
        seen_slugs.add(str(slug))
        if tpl.get("occasion") not in valid_occasions:
            errors.append(f"{slug}: invalid occasion {tpl.get('occasion')!r}")
        if not tpl.get("slots"):
            errors.append(f"{slug}: missing slots")
        for slot in tpl.get("slots", []):
            keys = slot.get("ingredient_keys") or []
            if not keys:
                errors.append(f"{slug}.{slot.get('role')}: empty ingredient_keys")
            for k in keys:
                if k not in LEGO_VOCABULARY:
                    errors.append(f"{slug}.{slot.get('role')}: unknown LEGO key {k!r}")
            gmin = slot.get("grams_min", 0)
            gdef = slot.get("grams_default", 0)
            gmax = slot.get("grams_max", 0)
            if not (0 < gmin <= gdef <= gmax):
                errors.append(f"{slug}.{slot.get('role')}: invalid grams range ({gmin}, {gdef}, {gmax})")
    return errors


def seed_meal_templates(cur: Any) -> int:
    """Idempotently upsert the canonical Chilean meal templates into meal_templates."""
    errs = validate_meal_templates()
    if errs:
        raise ValueError(f"Invalid meal_templates seed: {errs}")

    count = 0
    for tpl in CHILEAN_MEAL_TEMPLATES:
        cur.execute(
            """
            INSERT INTO meal_templates (
                slug, name, occasion, base_type, culture_tag,
                prep_time_min, tags, slots, compatibility_rules,
                sodium_cap_mg, is_active, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, TRUE, NOW())
            ON CONFLICT (slug) DO UPDATE SET
                name = EXCLUDED.name,
                occasion = EXCLUDED.occasion,
                base_type = EXCLUDED.base_type,
                culture_tag = EXCLUDED.culture_tag,
                prep_time_min = EXCLUDED.prep_time_min,
                tags = EXCLUDED.tags,
                slots = EXCLUDED.slots,
                compatibility_rules = EXCLUDED.compatibility_rules,
                sodium_cap_mg = EXCLUDED.sodium_cap_mg,
                is_active = TRUE,
                updated_at = NOW()
            """,
            (
                tpl["slug"],
                tpl["name"],
                tpl["occasion"],
                tpl["base_type"],
                tpl.get("culture_tag", "chile"),
                int(tpl.get("prep_time_min", 15)),
                list(tpl.get("tags", [])),
                json.dumps(tpl["slots"]),
                json.dumps(tpl.get("compatibility_rules", [])),
                int(tpl["sodium_cap_mg"]),
            ),
        )
        count += 1
    logger.info("Seeded %d Chilean meal templates", count)
    return count
