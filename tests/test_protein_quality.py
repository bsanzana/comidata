"""Unit tests for the 'Falso Fit' and protein source quality detector."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from worker.protein_quality import evaluate_protein_quality, split_ingredients


def test_split_ingredients_handles_parentheses_and_blends():
    tokens = split_ingredients(
        "Ingredientes: Mezcla proteica (colágeno hidrolizado, concentrado de suero de leche), "
        "maltodextrina, cobertura sabor chocolate (azúcar, aceite vegetal). Contiene leche."
    )
    assert tokens[0] == "mezcla proteica"
    assert tokens[1] == "colageno hidrolizado"
    assert tokens[2] == "concentrado de suero de leche"
    assert "maltodextrina" in tokens
    assert not any("contiene leche" in t for t in tokens)


def test_fake_fit_collagen_bar_with_maltodextrin():
    res = evaluate_protein_quality(
        name="Barrita High Protein Chocolate 45 g",
        ingredients="Mezcla proteica (colágeno hidrolizado, aislado de soya), jarabe de glucosa, maltodextrina, cacao.",
        protein_g_per_100=30.0,
        sugars_g_per_100=18.0,
        protein_per_100_kcal=7.5,
        base_unit="g",
    )
    assert res.is_fake_fit is True
    assert res.tier == "low"
    codes = {f["code"] for f in res.flags}
    assert "collagen_primary" in codes
    assert "added_sugar_maltodextrin" in codes


def test_legit_high_protein_yogurt_is_high_quality():
    res = evaluate_protein_quality(
        name="Yoghurt Batido Protein Natural 155 g",
        ingredients="Leche descremada fluida, concentrado de proteína de suero de leche, cepas lácticas, sucralosa.",
        protein_g_per_100=10.5,
        sugars_g_per_100=3.2,
        protein_per_100_kcal=16.0,
        base_unit="g",
    )
    assert res.is_fake_fit is False
    assert res.tier == "high"
    assert res.flags == []


def test_wheat_gluten_fake_fit_vs_normal_bread():
    # High protein bar using wheat gluten as main protein -> Falso Fit
    bar = evaluate_protein_quality(
        name="Barra Proteica Fit Vainilla 50 g",
        ingredients="Gluten de trigo, jarabe de fructosa, aceite de palma, proteína de suero.",
        protein_g_per_100=24.0,
        sugars_g_per_100=14.0,
        protein_per_100_kcal=6.0,
        base_unit="g",
    )
    assert bar.is_fake_fit is True
    assert any(f["code"] == "wheat_gluten_primary" for f in bar.flags)

    # Regular whole-wheat bread WITHOUT Fit/Protein claim -> NOT Falso Fit
    bread = evaluate_protein_quality(
        name="Pan de Molde Integral 500 g",
        ingredients="Harina integral de trigo, agua, gluten de trigo, levadura, sal.",
        protein_g_per_100=9.5,
        sugars_g_per_100=3.0,
        protein_per_100_kcal=3.8,
        base_unit="g",
    )
    assert bread.is_fake_fit is False


def test_high_sugar_protein_milk_flagged_as_fake_fit():
    res = evaluate_protein_quality(
        name="Leche High Protein Chocolate 200 ml",
        ingredients="Leche semidescremada, azúcar, proteína de leche, cacao, goma guar.",
        protein_g_per_100=7.5,
        sugars_g_per_100=8.5,
        protein_per_100_kcal=9.2,
        base_unit="ml",
    )
    assert res.is_fake_fit is True
    assert any(f["code"] == "added_sugar_maltodextrin" for f in res.flags)


def test_unknown_when_no_ingredients_and_no_conflicts():
    res = evaluate_protein_quality(
        name="Queso Gauda Laminado 250 g",
        ingredients=None,
        protein_g_per_100=24.0,
        sugars_g_per_100=0.5,
        protein_per_100_kcal=7.2,
        base_unit="g",
    )
    assert res.is_fake_fit is False
    assert res.tier == "unknown"
