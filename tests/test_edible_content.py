"""Unit tests for declared edible content resolution (no invented yield factors)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from worker.edible_content import (
    extract_drained_weight,
    has_inedible_refuse_risk,
    resolve_edible_net_content,
)
from worker.nutrition_parser import compute_protein_economics_detailed


def test_choro_fresco_granel_uses_nutrition_table_edible_portion() -> None:
    # Real DB case id=13240: Choro Fresco Granel ($2.690 / kg, 50 g x 5 servings = 250 g edible)
    tot, clp, res = compute_protein_economics_detailed(
        protein_g_per_100=11.9,
        net_content_value=1000.0,
        price_current=2690,
        protein_g_per_serving=5.95,
        serving_size_value=50.0,
        servings_per_container=5.0,
        base_unit="g",
        net_content_unit="g",
        serving_size_unit="g",
        name="Choro Fresco Granel",
        category_slug="carnes-y-aves",
    )
    assert res.status == "adjusted"
    assert res.source == "nutrition_table"
    assert res.value == 250.0
    assert res.unit == "g"
    assert res.yield_ratio == 0.25
    assert tot == 29.75
    assert clp == 90.42


def test_almejas_and_trutro_entero_use_nutrition_table() -> None:
    # id=13530: Almejas Corrientes Fresca Granel (1000g gross, 50g x 5 = 250g)
    res_clams = resolve_edible_net_content(
        name="Almejas Corrientes Fresca Granel",
        category_slug="carnes-y-aves",
        net_content_value=1000.0,
        net_content_unit="g",
        serving_size_value=50.0,
        serving_size_unit="g",
        servings_per_container=5.0,
        base_unit="g",
    )
    assert res_clams.status == "adjusted"
    assert res_clams.source == "nutrition_table"
    assert res_clams.value == 250.0

    # id=12989: Trutro Entero de Pollo kg (1000g gross, 80g x 10 = 800g)
    tot, clp, res_trutro = compute_protein_economics_detailed(
        protein_g_per_100=13.1,
        net_content_value=1000.0,
        price_current=4090,
        serving_size_value=80.0,
        servings_per_container=10.0,
        base_unit="g",
        net_content_unit="g",
        serving_size_unit="g",
        name="Trutro Entero de Pollo kg",
        category_slug="carnes-y-aves",
    )
    assert res_trutro.status == "adjusted"
    assert res_trutro.value == 800.0
    assert tot == 104.8
    assert clp == 39.03


def test_drained_weight_from_title_with_and_without_servings() -> None:
    assert extract_drained_weight("Atún Lomitos en Agua 104 g drenado, 160 g neto") == (104.0, "g")
    assert extract_drained_weight("Tripack Salmón en Agua 50 g drenado 3 un.") == (150.0, "g")

    # id=13468: Atún Lomitos en Aceite 208 g drenado, 320 g neto (servings_per_container is NULL)
    tot, clp, res = compute_protein_economics_detailed(
        protein_g_per_100=25.0,
        net_content_value=320.0,
        price_current=2872,
        serving_size_value=52.0,
        servings_per_container=None,
        base_unit="g",
        net_content_unit="g",
        serving_size_unit="g",
        name="Atún Lomitos en Aceite 208 g drenado, 320 g neto",
        category_slug="pescados-y-mariscos",
    )
    assert res.status == "adjusted"
    assert res.source == "drained_weight"
    assert res.value == 208.0
    assert res.yield_ratio == 0.65
    assert tot == 52.0
    assert clp == 55.23


def test_refuse_without_servings_marked_doubtful_never_invents_factors() -> None:
    doubtful_cases = [
        ("Choro Maltón Fresco Granel", "pescados-y-mariscos", 1000.0, 50.0, 0.0),
        ("Machas Frescas Granel", "carnes-y-aves", 1000.0, 50.0, 0.0),
        ("Salmón Entero Fresco Granel", "pescados-y-mariscos", 3000.0, 100.0, 0.0),
        ("Congrio Dorado Entero Fresco Granel", "pescados-y-mariscos", 2000.0, 100.0, 0.0),
        ("Asado de Tira kg", "carnes-y-aves", 1000.0, 200.0, None),
        ("Trutro Largo Don Pollo kg", "carnes-y-aves", 900.0, 80.0, None),
        ("Pierna Entera de Cerdo Don Cerdo Granel kg", "carnes-y-aves", 1000.0, 100.0, 0.0),
    ]
    for name, cat, net_val, srv_val, srv_cnt in doubtful_cases:
        tot, clp, res = compute_protein_economics_detailed(
            protein_g_per_100=18.0,
            net_content_value=net_val,
            price_current=5000,
            serving_size_value=srv_val,
            servings_per_container=srv_cnt,
            base_unit="g",
            net_content_unit="g",
            serving_size_unit="g",
            name=name,
            category_slug=cat,
        )
        assert res.status == "doubtful", f"Expected doubtful for {name}, got {res}"
        assert res.source == "doubtful"
        assert res.guardrail == "refuse_missing_servings"
        assert tot is None and clp is None

    # Clean boneless fillet with srv_cnt=0 must NOT be marked doubtful
    assert has_inedible_refuse_risk("Salmón Filete Fresco Granel", "carnes-y-aves") is None
    assert has_inedible_refuse_risk("Pulpa de Cerdo Sin Hueso Don Cerdo Granel kg", "carnes-y-aves") is None


def test_guardrail_d_corrupt_low_ratio_marked_doubtful() -> None:
    for name, net_val, srv_val, srv_cnt in [
        ("Baby Back Ribs Cuisine & Co kg", 1000.0, 36.0, 1.0),
        ("Pulpo Entero Granel", 1300.0, 50.0, 2.0),
        ("Camarón Crudo con Cáscara Jumbo 1 kg", 1000.0, 50.0, 2.0),
        ("Camarón Cocido con Cola Jumbo Granel", 500.0, 85.0, 1.0),
    ]:
        tot, clp, res = compute_protein_economics_detailed(
            protein_g_per_100=14.0,
            net_content_value=net_val,
            price_current=15000,
            serving_size_value=srv_val,
            servings_per_container=srv_cnt,
            base_unit="g",
            net_content_unit="g",
            serving_size_unit="g",
            name=name,
            category_slug="pescados-y-mariscos",
        )
        assert res.status == "doubtful", f"Expected doubtful for {name}, got {res}"
        assert res.guardrail == "corrupt_table_ratio"
        assert tot is None and clp is None


def test_guardrail_a_protects_multipacks_and_single_serving_templates() -> None:
    # id=8289: Pack 12 un. Leche Colun 1 L (12000 ml total, table shows 1 single carton = 1000 ml)
    res_milk = resolve_edible_net_content(
        name="Pack 12 un. Leche Colun Semidescremada Chocolate 1 L",
        category_slug="lacteos",
        net_content_value=12000.0,
        net_content_unit="ml",
        serving_size_value=200.0,
        serving_size_unit="ml",
        servings_per_container=5.0,
        base_unit="ml",
    )
    assert res_milk.status == "verified"
    assert res_milk.value == 12000.0
    assert res_milk.guardrail == "multipack_single_unit"

    # id=13176: Hamburguesa de Vacuno San Jorge 900 g (table shows 1 single patty = 90 g x 1)
    res_burger = resolve_edible_net_content(
        name="Hamburguesa de Vacuno San Jorge 900 g",
        category_slug="carnes-y-aves",
        net_content_value=900.0,
        net_content_unit="g",
        serving_size_value=90.0,
        serving_size_unit="g",
        servings_per_container=1.0,
        base_unit="g",
    )
    assert res_burger.status == "verified"
    assert res_burger.value == 900.0
    assert res_burger.guardrail == "multipack_single_unit"


def test_guardrail_b_protects_granel_100g_and_allows_unmultiplied_packs() -> None:
    # id=14059: Queso Gauda Colun Laminado Granel ($1.426 for 100 g, Jumbo pasted 300 g table)
    res_cheese = resolve_edible_net_content(
        name="Queso Gauda Colun Laminado Granel",
        category_slug="quesos-y-fiambres",
        net_content_value=100.0,
        net_content_unit="g",
        serving_size_value=30.0,
        serving_size_unit="g",
        servings_per_container=10.0,
        base_unit="g",
    )
    assert res_cheese.status == "verified"
    assert res_cheese.value == 100.0
    assert res_cheese.guardrail == "table_gt_purchased"

    # id=13035: Hamburguesa de Vacuno Super Beef 100 g 10 un. (title parsed as 100 g, table says 100 g x 10 = 1000 g)
    res_pack = resolve_edible_net_content(
        name="Hamburguesa de Vacuno Super Beef 100 g 10 un.",
        category_slug="carnes-y-aves",
        net_content_value=100.0,
        net_content_unit="g",
        serving_size_value=100.0,
        serving_size_unit="g",
        servings_per_container=10.0,
        base_unit="g",
    )
    assert res_pack.status == "adjusted"
    assert res_pack.source == "nutrition_table"
    assert res_pack.value == 1000.0


def test_guardrail_c_protects_boneless_vacuum_beef_and_boneless_chicken() -> None:
    # id=12983: Lomo Vetado al Vacío 2.2 kg aprox. (Jumbo 5 x 100 g boilerplate)
    res_beef = resolve_edible_net_content(
        name="Lomo Vetado al Vacío 2.2 kg aprox.",
        category_slug="carnes-y-aves",
        net_content_value=2200.0,
        net_content_unit="g",
        serving_size_value=100.0,
        serving_size_unit="g",
        servings_per_container=5.0,
        base_unit="g",
    )
    assert res_beef.status == "verified"
    assert res_beef.value == 2200.0
    assert res_beef.guardrail == "boneless_vacuum_template"

    # id=13031: Pechuga Deshuesada de Pollo Super Pollo Granel (1 kg, Jumbo 5 x 100 g boilerplate)
    res_chicken = resolve_edible_net_content(
        name="Pechuga Deshuesada de Pollo Super Pollo Granel",
        category_slug="carnes-y-aves",
        net_content_value=1000.0,
        net_content_unit="g",
        serving_size_value=100.0,
        serving_size_unit="g",
        servings_per_container=5.0,
        base_unit="g",
    )
    assert res_chicken.status == "verified"
    assert res_chicken.value == 1000.0
    assert res_chicken.guardrail == "boneless_vacuum_template"


def test_guardrail_e_ice_cream_vs_reconstituted_powder() -> None:
    # id=12875: Helado 1 L (1000 ml volume, 68 g x 10 = 680 g actual mass) -> uses 680 g
    res_ice = resolve_edible_net_content(
        name="Helado San Francisco 0% Azúcar Café Latte 1 L",
        category_slug="lacteos",
        net_content_value=1000.0,
        net_content_unit="ml",
        serving_size_value=68.0,
        serving_size_unit="g",
        servings_per_container=10.0,
        base_unit="g",
    )
    assert res_ice.status == "adjusted"
    assert res_ice.source == "nutrition_table"
    assert res_ice.value == 680.0
    assert res_ice.unit == "g"

    # id=16118: Saborizante 300 g with 210 ml x 21 = 4410 ml reconstituted milk drink -> doubtful
    tot, clp, res_pow = compute_protein_economics_detailed(
        protein_g_per_100=9.7,
        net_content_value=300.0,
        price_current=3490,
        protein_g_per_serving=20.37,
        serving_size_value=210.0,
        servings_per_container=21.0,
        base_unit="ml",
        net_content_unit="g",
        serving_size_unit="ml",
        name="Saborizante de Leche Chocolate ActivGo Bolsa 300 g",
        category_slug="despensa",
    )
    assert res_pow.status == "doubtful"
    assert res_pow.guardrail == "reconstituted_powder"
    assert tot is None and clp is None
