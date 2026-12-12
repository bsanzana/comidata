"""Unit tests for 60d price stats, real deals vs inflated discounts, shrinkflation, and real-food benchmarks."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from worker.analytics_engine import (
    PriceObservation,
    SpecSnapshot,
    compute_price_stats_60d,
    compute_real_food_equivalence,
    detect_shrinkflation,
)


def test_real_deal_vs_inflated_cyber_discount():
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
    # Product sat at $2000 for 50 days, bumped to $2600 for 3 days before Cyber, then "discounted" to $2050
    obs_inflated = [
        PriceObservation(2000, now - timedelta(days=55)),
        PriceObservation(2000, now - timedelta(days=30)),
        PriceObservation(2000, now - timedelta(days=10)),
        PriceObservation(2600, now - timedelta(days=3)),
        PriceObservation(2050, now - timedelta(hours=2)),
    ]
    st_inflated = compute_price_stats_60d(
        obs_inflated,
        current_price=2050,
        price_normal=2600,
        in_stock=True,
        now=now,
    )
    assert st_inflated.median_price_60d == 2000.0
    assert st_inflated.is_real_deal is False
    assert st_inflated.is_inflated_discount is True

    # Legitimate 20% drop to $1600 after 50 days at $2000
    obs_real = [
        PriceObservation(2000, now - timedelta(days=50)),
        PriceObservation(2000, now - timedelta(days=25)),
        PriceObservation(2000, now - timedelta(days=5)),
        PriceObservation(1600, now - timedelta(hours=1)),
    ]
    st_real = compute_price_stats_60d(
        obs_real,
        current_price=1600,
        price_normal=2000,
        in_stock=True,
        now=now,
    )
    assert st_real.median_price_60d == 2000.0
    assert st_real.time_weighted_avg_60d is not None and st_real.time_weighted_avg_60d > 1950.0
    assert st_real.discount_vs_median_pct == 20.0
    assert st_real.is_real_deal is True
    assert st_real.is_all_time_low_60d is True
    assert st_real.is_inflated_discount is False


def test_insufficient_history_does_not_trigger_real_deal():
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
    obs = [
        PriceObservation(2000, now - timedelta(days=2)),
        PriceObservation(1500, now - timedelta(hours=1)),
    ]
    st = compute_price_stats_60d(obs, current_price=1500, price_normal=2000, in_stock=True, now=now)
    assert st.days_observed_60d < 7
    assert st.is_real_deal is False
    assert st.is_inflated_discount is False


def test_detect_shrinkflation_net_and_protein_with_guards():
    # 1. Package shrinkflation: 200g -> 165g at the same $1500 price
    evs_net = detect_shrinkflation(
        "Yogurt Proteina Frutilla",
        SpecSnapshot(net_content_value=200.0, net_content_unit="g", price_current=1500),
        SpecSnapshot(net_content_value=165.0, net_content_unit="g", price_current=1500),
    )
    assert len(evs_net) == 1
    assert evs_net[0].alert_type == "shrinkflation_net"
    assert evs_net[0].details["net_drop_pct"] == 17.5
    assert evs_net[0].details["effective_price_increase_pct"] == 21.2

    # 2. Protein skimpflation: 12g/100 -> 9.5g/100 at same price
    evs_prot = detect_shrinkflation(
        "Leche High Protein",
        SpecSnapshot(protein_g_per_100=12.0, energy_kcal_per_100=85.0, price_current=1890),
        SpecSnapshot(protein_g_per_100=9.5, energy_kcal_per_100=80.0, price_current=1890),
    )
    assert len(evs_prot) == 1
    assert evs_prot[0].alert_type == "shrinkflation_protein"
    assert evs_prot[0].details["protein_drop_pct"] == 20.8

    # 3. Guard: incompatible units (g -> ml) must NOT fire shrinkflation
    assert detect_shrinkflation(
        "Bebida",
        SpecSnapshot(net_content_value=200.0, net_content_unit="g", price_current=1000),
        SpecSnapshot(net_content_value=150.0, net_content_unit="ml", price_current=1000),
    ) == []

    # 4. Guard: physically impossible OCR (protein*4 > kcal*1.25) must NOT fire skimpflation
    assert detect_shrinkflation(
        "Queso OCR Malo",
        SpecSnapshot(protein_g_per_100=80.0, energy_kcal_per_100=100.0, price_current=3000),
        SpecSnapshot(protein_g_per_100=24.0, energy_kcal_per_100=300.0, price_current=3000),
    ) == []


def test_real_food_equivalence_matches_user_example():
    # Bar costs $1.800 for 15 g protein; egg is 6 g protein for $240 -> 2.5 eggs = $600 (3.0x)
    eq = compute_real_food_equivalence(1800, 15.0, benchmark_protein_g_per_unit=6.0, benchmark_unit_price_clp=240.0)
    assert eq is not None
    assert eq["units"] == 2.5
    assert eq["equivalent_cost_clp"] == 600.0
    assert eq["price_ratio"] == 3.0
