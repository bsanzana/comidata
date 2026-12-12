"""Analytics engine: 60-day price stats (TWA + median), real deals, shrinkflation, and real-food benchmarks."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Sequence

import httpx

logger = logging.getLogger("worker.analytics")

DEFAULT_BENCHMARKS: tuple[dict[str, Any], ...] = (
    {
        "slug": "egg",
        "label": "Huevos",
        "unit_label": "huevo",
        "protein_g_per_unit": 6.0,
        "unit_price_clp": 240.0,
    },
    {
        "slug": "chicken_breast",
        "label": "Pechuga de pollo",
        "unit_label": "100 g de pechuga",
        "protein_g_per_unit": 23.0,
        "unit_price_clp": 650.0,
    },
)

_EGG_COUNT_RE = re.compile(r"\b(\d{1,2})\s*(?:un\.?|unidades|u\.?|huevos?)\b", re.IGNORECASE)


@dataclass(slots=True)
class PriceObservation:
    price_current: int
    recorded_at: datetime
    price_normal: int | None = None
    in_stock: bool | None = None


@dataclass(slots=True)
class PriceStats60d:
    avg_price_60d: float | None
    median_price_60d: float | None
    time_weighted_avg_60d: float | None
    min_price_60d: int | None
    max_price_60d: int | None
    observations_60d: int
    days_observed_60d: int
    discount_vs_median_pct: float | None
    is_real_deal: bool
    is_inflated_discount: bool
    is_all_time_low_60d: bool


@dataclass(slots=True)
class SpecSnapshot:
    net_content_value: float | None = None
    net_content_unit: str | None = None
    protein_g_per_100: float | None = None
    energy_kcal_per_100: float | None = None
    price_current: int | None = None


@dataclass(slots=True)
class ShrinkflationEvent:
    alert_type: str  # 'shrinkflation_net' | 'shrinkflation_protein'
    severity: str
    title: str
    details: dict[str, Any]
    dedup_suffix: str


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_price_stats_60d(
    observations: Sequence[PriceObservation],
    *,
    current_price: int | None,
    price_normal: int | None,
    in_stock: bool | None,
    now: datetime | None = None,
    window_days: int = 60,
    min_days: int = 7,
    min_observations: int = 3,
) -> PriceStats60d:
    """Compute 60-day median, simple average, and time-weighted average (step function)."""
    ref_now = _ensure_utc(now or datetime.now(timezone.utc))
    window_start = ref_now - timedelta(days=window_days)

    valid = sorted(
        (
            PriceObservation(
                price_current=int(o.price_current),
                recorded_at=_ensure_utc(o.recorded_at),
                price_normal=int(o.price_normal) if o.price_normal is not None else None,
                in_stock=o.in_stock,
            )
            for o in observations
            if o.price_current is not None and int(o.price_current) > 0
        ),
        key=lambda o: o.recorded_at,
    )

    in_window = [o for o in valid if window_start <= o.recorded_at <= ref_now]
    prior = [o for o in valid if o.recorded_at < window_start]

    # Anchor start of window with the last known price before window_start if available
    timeline: list[PriceObservation] = []
    if prior:
        timeline.append(PriceObservation(price_current=prior[-1].price_current, recorded_at=window_start))
    timeline.extend(in_window)

    if not timeline:
        return PriceStats60d(
            avg_price_60d=None,
            median_price_60d=None,
            time_weighted_avg_60d=None,
            min_price_60d=None,
            max_price_60d=None,
            observations_60d=0,
            days_observed_60d=0,
            discount_vs_median_pct=None,
            is_real_deal=False,
            is_inflated_discount=False,
            is_all_time_low_60d=False,
        )

    prices = [o.price_current for o in timeline]
    avg_p = round(sum(prices) / len(prices), 2)
    med_p = round(float(median(prices)), 2)
    min_p = min(prices)
    max_p = max(prices)

    # Time-weighted average (step function from first point in timeline up to ref_now)
    total_sec = 0.0
    weighted_sum = 0.0
    for idx, obs in enumerate(timeline):
        next_t = timeline[idx + 1].recorded_at if idx + 1 < len(timeline) else ref_now
        dur = max(0.0, (next_t - obs.recorded_at).total_seconds())
        weighted_sum += obs.price_current * dur
        total_sec += dur
    twa_p = round(weighted_sum / total_sec, 2) if total_sec > 0 else avg_p

    earliest = timeline[0].recorded_at
    days_obs = max(0, int((ref_now - earliest).total_seconds() // 86400))
    obs_count = len(in_window) if in_window else len(timeline)

    eff_current = int(current_price) if current_price is not None and int(current_price) > 0 else timeline[-1].price_current
    discount_vs_median = round(((med_p - eff_current) / med_p) * 100.0, 1) if med_p > 0 else None

    has_history = days_obs >= min_days and obs_count >= min_observations
    ref_price = min(med_p, twa_p)
    is_real_deal = bool(
        in_stock is True
        and has_history
        and eff_current > 0
        and eff_current <= ref_price * 0.90
    )
    is_inflated_discount = bool(
        has_history
        and price_normal is not None
        and int(price_normal) >= eff_current * 1.10
        and eff_current >= med_p * 0.98
    )
    is_all_time_low = bool(
        is_real_deal
        and eff_current <= min_p
        and max_p > min_p
    )

    return PriceStats60d(
        avg_price_60d=avg_p,
        median_price_60d=med_p,
        time_weighted_avg_60d=twa_p,
        min_price_60d=min_p,
        max_price_60d=max_p,
        observations_60d=obs_count,
        days_observed_60d=days_obs,
        discount_vs_median_pct=discount_vs_median,
        is_real_deal=is_real_deal,
        is_inflated_discount=is_inflated_discount,
        is_all_time_low_60d=is_all_time_low,
    )


def _is_physically_plausible(prot_100: float | None, kcal_100: float | None) -> bool:
    if prot_100 is None or prot_100 < 0 or prot_100 > 100:
        return False
    if kcal_100 is None or kcal_100 <= 0 or kcal_100 > 950:
        return False
    # Protein alone cannot exceed total kcal by > 25%
    if (prot_100 * 4.0) > (kcal_100 * 1.25):
        return False
    return True


def detect_shrinkflation(
    product_name: str,
    old_spec: SpecSnapshot,
    new_spec: SpecSnapshot,
) -> list[ShrinkflationEvent]:
    """Detect package shrinkflation (-3% net content) or protein skimpflation (-8% protein)."""
    events: list[ShrinkflationEvent] = []
    old_price = old_spec.price_current
    new_price = new_spec.price_current
    price_maintained_or_up = (
        old_price is not None
        and new_price is not None
        and old_price > 0
        and new_price >= old_price * 0.98
    )

    # 1. Package net content shrinkflation
    if (
        old_spec.net_content_value is not None
        and new_spec.net_content_value is not None
        and old_spec.net_content_value > 0
        and new_spec.net_content_value > 0
        and old_spec.net_content_unit
        and old_spec.net_content_unit == new_spec.net_content_unit
    ):
        old_net = float(old_spec.net_content_value)
        new_net = float(new_spec.net_content_value)
        shrink_ratio = (old_net - new_net) / old_net
        effective_price_up_pct: float | None = None
        if old_price and new_price and old_price > 0 and new_price > 0:
            old_per_100 = old_price / old_net
            new_per_100 = new_price / new_net
            effective_price_up_pct = round(((new_per_100 - old_per_100) / old_per_100) * 100.0, 1)

        if shrink_ratio >= 0.03 and (price_maintained_or_up or (effective_price_up_pct is not None and effective_price_up_pct >= 5.0)):
            unit = new_spec.net_content_unit
            pct_drop = round(shrink_ratio * 100.0, 1)
            events.append(
                ShrinkflationEvent(
                    alert_type="shrinkflation_net",
                    severity="high" if pct_drop >= 10.0 else "warning",
                    title=f"Reduflación de envase ({old_net:g} → {new_net:g} {unit}): {product_name}",
                    details={
                        "old_net_content": old_net,
                        "new_net_content": new_net,
                        "unit": unit,
                        "net_drop_pct": pct_drop,
                        "old_price": old_price,
                        "new_price": new_price,
                        "effective_price_increase_pct": effective_price_up_pct,
                    },
                    dedup_suffix=f"{old_net:g}->{new_net:g}{unit}",
                )
            )

    # 2. Protein skimpflation (formula downgrade)
    if (
        _is_physically_plausible(old_spec.protein_g_per_100, old_spec.energy_kcal_per_100)
        and _is_physically_plausible(new_spec.protein_g_per_100, new_spec.energy_kcal_per_100)
    ):
        old_p = float(old_spec.protein_g_per_100)  # type: ignore[arg-type]
        new_p = float(new_spec.protein_g_per_100)  # type: ignore[arg-type]
        abs_drop = old_p - new_p
        rel_drop = abs_drop / old_p if old_p > 0 else 0.0
        if rel_drop >= 0.08 and abs_drop >= 0.8 and (price_maintained_or_up or old_price is None or new_price is None):
            pct_drop = round(rel_drop * 100.0, 1)
            events.append(
                ShrinkflationEvent(
                    alert_type="shrinkflation_protein",
                    severity="high" if pct_drop >= 15.0 else "warning",
                    title=f"Menor proteína en fórmula ({old_p:g} → {new_p:g} g/100): {product_name}",
                    details={
                        "old_protein_g_per_100": old_p,
                        "new_protein_g_per_100": new_p,
                        "protein_drop_pct": pct_drop,
                        "old_price": old_price,
                        "new_price": new_price,
                    },
                    dedup_suffix=f"{old_p:g}->{new_p:g}g",
                )
            )

    return events


def compute_real_food_equivalence(
    price_clp: float,
    protein_grams: float,
    *,
    benchmark_protein_g_per_unit: float = 6.0,
    benchmark_unit_price_clp: float = 240.0,
) -> dict[str, float] | None:
    """Compute how many benchmark units (e.g. eggs) match a product's protein and cost."""
    if price_clp <= 0 or protein_grams <= 0 or benchmark_protein_g_per_unit <= 0 or benchmark_unit_price_clp <= 0:
        return None
    units = round(protein_grams / benchmark_protein_g_per_unit, 1)
    equiv_cost = round((protein_grams / benchmark_protein_g_per_unit) * benchmark_unit_price_clp)
    ratio = round(price_clp / equiv_cost, 2) if equiv_cost > 0 else 0.0
    return {
        "units": units,
        "equivalent_cost_clp": float(equiv_cost),
        "price_ratio": ratio,
    }


def dispatch_webhook_alert(webhook_url: str | None, payload: dict[str, Any]) -> bool:
    """Best-effort non-blocking webhook dispatch (Discord/Slack/Ntfy/custom JSON)."""
    if not webhook_url:
        return False
    try:
        # Include both 'content' (Discord/Slack friendly) and structured fields
        body = {
            "content": payload.get("title", "Alerta Comidata"),
            **payload,
        }
        resp = httpx.post(webhook_url, json=body, timeout=3.0)
        return 200 <= resp.status_code < 300
    except Exception as exc:
        logger.debug("Webhook dispatch failed (ignored): %s", exc)
        return False


def insert_dedup_alert(
    cur: Any,
    *,
    product_id: int,
    alert_type: str,
    severity: str,
    title: str,
    details: dict[str, Any],
    dedup_key: str,
    webhook_url: str | None = None,
) -> bool:
    """Insert an alert idempotently; returns True only if newly created."""
    cur.execute(
        """
        INSERT INTO product_alerts (product_id, alert_type, severity, title, details, dedup_key)
        VALUES (%s, %s, %s, %s, %s::jsonb, %s)
        ON CONFLICT (dedup_key) DO NOTHING
        RETURNING id
        """,
        (product_id, alert_type, severity, title[:300], json.dumps(details), dedup_key),
    )
    created = cur.fetchone() is not None
    if created and webhook_url:
        dispatch_webhook_alert(
            webhook_url,
            {
                "product_id": product_id,
                "alert_type": alert_type,
                "severity": severity,
                "title": title,
                "details": details,
            },
        )
    return created


def recompute_product_price_stats(
    cur: Any,
    product_id: int,
    *,
    emit_alert: bool = True,
    webhook_url: str | None = None,
) -> PriceStats60d | None:
    """Recompute 60-day stats for a product inside an active transaction and emit real_deal alert if triggered."""
    cur.execute(
        """
        SELECT id, name, price_current, price_normal, in_stock, catalog_status
        FROM products
        WHERE id = %s
        """,
        (product_id,),
    )
    prod = cur.fetchone()
    if not prod:
        return None
    if isinstance(prod, tuple):
        p_id, p_name, p_curr, p_norm, p_stock, p_status = prod
    else:
        p_id = prod["id"]
        p_name = prod["name"]
        p_curr = prod["price_current"]
        p_norm = prod["price_normal"]
        p_stock = prod["in_stock"]
        p_status = prod["catalog_status"]

    cur.execute(
        """
        SELECT price_current, price_normal, in_stock, recorded_at
        FROM price_history
        WHERE product_id = %s
          AND recorded_at >= NOW() - INTERVAL '90 days'
        ORDER BY recorded_at ASC
        """,
        (p_id,),
    )
    rows = cur.fetchall()
    obs: list[PriceObservation] = []
    for r in rows:
        if isinstance(r, tuple):
            obs.append(PriceObservation(price_current=r[0], price_normal=r[1], in_stock=r[2], recorded_at=r[3]))
        else:
            obs.append(
                PriceObservation(
                    price_current=r["price_current"],
                    price_normal=r["price_normal"],
                    in_stock=r["in_stock"],
                    recorded_at=r["recorded_at"],
                )
            )

    stats = compute_price_stats_60d(
        obs,
        current_price=p_curr,
        price_normal=p_norm,
        in_stock=p_stock if p_status == "active" else False,
    )

    cur.execute(
        """
        INSERT INTO product_price_stats (
            product_id, avg_price_60d, median_price_60d, time_weighted_avg_60d,
            min_price_60d, max_price_60d, observations_60d, days_observed_60d,
            discount_vs_median_pct, is_real_deal, is_inflated_discount, computed_at
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
        ON CONFLICT (product_id) DO UPDATE SET
            avg_price_60d = EXCLUDED.avg_price_60d,
            median_price_60d = EXCLUDED.median_price_60d,
            time_weighted_avg_60d = EXCLUDED.time_weighted_avg_60d,
            min_price_60d = EXCLUDED.min_price_60d,
            max_price_60d = EXCLUDED.max_price_60d,
            observations_60d = EXCLUDED.observations_60d,
            days_observed_60d = EXCLUDED.days_observed_60d,
            discount_vs_median_pct = EXCLUDED.discount_vs_median_pct,
            is_real_deal = EXCLUDED.is_real_deal,
            is_inflated_discount = EXCLUDED.is_inflated_discount,
            computed_at = NOW()
        """,
        (
            p_id,
            stats.avg_price_60d,
            stats.median_price_60d,
            stats.time_weighted_avg_60d,
            stats.min_price_60d,
            stats.max_price_60d,
            stats.observations_60d,
            stats.days_observed_60d,
            stats.discount_vs_median_pct,
            stats.is_real_deal,
            stats.is_inflated_discount,
        ),
    )

    if emit_alert and stats.is_real_deal and p_curr and stats.median_price_60d:
        iso_week = datetime.now(timezone.utc).strftime("%Y-%W")
        alert_type = "all_time_low_60d" if stats.is_all_time_low_60d else "real_deal"
        pct = abs(stats.discount_vs_median_pct or 0.0)
        insert_dedup_alert(
            cur,
            product_id=int(p_id),
            alert_type=alert_type,
            severity="high" if pct >= 20.0 or stats.is_all_time_low_60d else "info",
            title=f"Baja real −{pct:.0f} % (${int(p_curr):,} vs mediana ${round(stats.median_price_60d):,}): {p_name}".replace(",", "."),
            details={
                "price_current": int(p_curr),
                "median_price_60d": stats.median_price_60d,
                "time_weighted_avg_60d": stats.time_weighted_avg_60d,
                "min_price_60d": stats.min_price_60d,
                "discount_vs_median_pct": stats.discount_vs_median_pct,
                "days_observed_60d": stats.days_observed_60d,
            },
            dedup_key=f"{alert_type}:{p_id}:{int(p_curr)}:{iso_week}",
            webhook_url=webhook_url,
        )

    return stats


def refresh_protein_benchmarks(cur: Any) -> dict[str, float]:
    """Seed fallback real-food benchmarks and update dynamically from active in-stock supermarket data."""
    results: dict[str, float] = {}

    for b in DEFAULT_BENCHMARKS:
        clp_g = round(b["unit_price_clp"] / b["protein_g_per_unit"], 2)
        cur.execute(
            """
            INSERT INTO protein_benchmarks (
                slug, label, unit_label, protein_g_per_unit, unit_price_clp, clp_per_gram_protein, source, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, 'fallback', NOW())
            ON CONFLICT (slug) DO NOTHING
            """,
            (b["slug"], b["label"], b["unit_label"], b["protein_g_per_unit"], b["unit_price_clp"], clp_g),
        )
        results[b["slug"]] = b["unit_price_clp"]

    # 1. Dynamic egg unit price from active in-stock egg cartons
    cur.execute(
        """
        SELECT name, price_current
        FROM products
        WHERE catalog_status = 'active'
          AND in_stock IS TRUE
          AND price_current > 0
          AND (category_slug = 'huevos' OR name ~* '\\bhuevos?\\b')
          AND name !~* 'chocolate|pascua|kinder|fideos|pasta|mayonesa|galleta'
        """
    )
    egg_unit_prices: list[float] = []
    for row in cur.fetchall():
        name, price = (row[0], row[1]) if isinstance(row, tuple) else (row["name"], row["price_current"])
        m = _EGG_COUNT_RE.search(str(name or ""))
        if m:
            cnt = int(m.group(1))
            if 6 <= cnt <= 60:
                per_egg = float(price) / cnt
                if 100.0 <= per_egg <= 600.0:
                    egg_unit_prices.append(per_egg)
    if len(egg_unit_prices) >= 3:
        med_egg = round(float(median(egg_unit_prices)), 0)
        cur.execute(
            """
            UPDATE protein_benchmarks
            SET unit_price_clp = %s,
                clp_per_gram_protein = ROUND((%s::numeric) / protein_g_per_unit, 2),
                source = 'db_median',
                updated_at = NOW()
            WHERE slug = 'egg'
            """,
            (med_egg, med_egg),
        )
        results["egg"] = med_egg

    # 2. Dynamic chicken breast price per 100 g
    cur.execute(
        """
        SELECT price_current, net_content_value
        FROM products
        WHERE catalog_status = 'active'
          AND in_stock IS TRUE
          AND price_current > 0
          AND net_content_value >= 250
          AND net_content_unit = 'g'
          AND name ~* 'pechuga'
          AND name ~* 'pollo'
          AND name !~* 'empanizad|nugget|hamburguesa|jamon|laminad|sabor'
        """
    )
    chicken_per_100g: list[float] = []
    for row in cur.fetchall():
        price, net_g = (row[0], row[1]) if isinstance(row, tuple) else (row["price_current"], row["net_content_value"])
        per_100 = (float(price) * 100.0) / float(net_g)
        if 250.0 <= per_100 <= 1800.0:
            chicken_per_100g.append(per_100)
    if len(chicken_per_100g) >= 2:
        med_chicken = round(float(median(chicken_per_100g)), 0)
        cur.execute(
            """
            UPDATE protein_benchmarks
            SET unit_price_clp = %s,
                clp_per_gram_protein = ROUND((%s::numeric) / protein_g_per_unit, 2),
                source = 'db_median',
                updated_at = NOW()
            WHERE slug = 'chicken_breast'
            """,
            (med_chicken, med_chicken),
        )
        results["chicken_breast"] = med_chicken

    return results
