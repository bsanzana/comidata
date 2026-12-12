"""Unit tests for caloric efficiency (protein-to-calorie ratio) calculations."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from worker.nutrition_parser import compute_caloric_efficiency


def test_caloric_efficiency_egg_whites_vs_sugary_bar():
    # Egg whites / Whey: 20 g protein in 110 kcal
    pct, g_per_100_kcal, kcal_20g = compute_caloric_efficiency(20.0, 110.0)
    assert pct == 72.7
    assert g_per_100_kcal == 18.18
    assert kcal_20g == 110.0

    # Sugary protein bar: 20 g protein in 320 kcal
    pct_b, g_per_100_b, kcal_20g_b = compute_caloric_efficiency(20.0, 320.0)
    assert pct_b == 25.0
    assert g_per_100_b == 6.25
    assert kcal_20g_b == 320.0


def test_caloric_efficiency_per_serving_fallback_and_edge_cases():
    # Fallback to per-serving when per-100 is missing
    pct, g100, k20 = compute_caloric_efficiency(
        None,
        None,
        protein_g_per_serving=15.0,
        energy_kcal_per_serving=150.0,
    )
    assert pct == 40.0
    assert g100 == 10.0
    assert k20 == 200.0

    # Zero kcal or missing data returns None tuple
    assert compute_caloric_efficiency(10.0, 0.0) == (None, None, None)
    assert compute_caloric_efficiency(None, 120.0) == (None, None, None)

    # Zero protein returns 0 efficiency and None kcal_for_20g
    pct0, g0, k20_0 = compute_caloric_efficiency(0.0, 100.0)
    assert pct0 == 0.0
    assert g0 == 0.0
    assert k20_0 is None

    # Clamps rounding artifacts > 100%
    pct_max, g_max, _ = compute_caloric_efficiency(26.0, 100.0)
    assert pct_max == 100.0
    assert g_max == 25.0
