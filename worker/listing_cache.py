"""Thread-safe in-memory dual-hash cache for fast O(1) listing sweep filtering."""

from __future__ import annotations

import hashlib
import re
import threading
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Literal

ChangeKind = Literal[
    "new",
    "resurrected",
    "both_changed",
    "price_changed",
    "meta_changed",
    "unchanged_needs_snapshot",
    "unchanged",
]


def _norm_str(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip().lower()


def _norm_num(val: int | float | None) -> str:
    if val is None:
        return ""
    try:
        f = float(val)
    except (TypeError, ValueError):
        return ""
    if abs(f - round(f)) < 1e-6:
        return str(int(round(f)))
    return f"{f:.2f}"


def _hash64(payload: str) -> str:
    """Fast deterministic 64-bit hex digest using C-accelerated stdlib blake2b."""
    return hashlib.blake2b(payload.encode("utf-8"), digest_size=8).hexdigest()


def compute_price_hash(
    price_current: int | float | None,
    price_normal: int | float | None,
    in_stock: bool | None,
) -> str:
    """Deterministic hash of fast-changing commercial listing fields."""
    pc = str(int(price_current)) if price_current is not None and int(price_current) > 0 else ""
    pn = str(int(price_normal)) if price_normal is not None and int(price_normal) > 0 else pc
    st = "" if in_stock is None else ("1" if bool(in_stock) else "0")
    return _hash64(f"p:{pc}|pn:{pn}|st:{st}")


def compute_meta_hash(
    name: str | None,
    net_content_value: float | None,
    net_content_unit: str | None,
    url: str | None,
    image_url: str | None,
) -> str:
    """Deterministic hash of slow-changing product identity/packaging fields."""
    payload = "|".join(
        (
            f"n:{_norm_str(name)}",
            f"nv:{_norm_num(net_content_value)}",
            f"nu:{_norm_str(net_content_unit)}",
            f"u:{_norm_str(url)}",
            f"img:{_norm_str(image_url)}",
        )
    )
    return _hash64(payload)


def compute_ingredients_hash(ingredients: str | None) -> str | None:
    """Normalized hash of an ingredients statement for formula-change detection."""
    if not ingredients or not str(ingredients).strip():
        return None
    nfkd = unicodedata.normalize("NFKD", str(ingredients))
    ascii_str = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9,.;()%\s]", " ", ascii_str.lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None
    return _hash64(f"ing:{cleaned}")


@dataclass(slots=True)
class CachedSkuState:
    product_id: int
    price_hash: str | None
    meta_hash: str | None
    catalog_status: str = "active"
    last_price_history_at: datetime | None = None


class ListingMemoryCache:
    """O(1) RAM map of SKU -> CachedSkuState with thread-safe access."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._by_sku: dict[str, CachedSkuState] = {}

    def __len__(self) -> int:
        with self._lock:
            return len(self._by_sku)

    def load(self, rows: Iterable[dict[str, Any]]) -> int:
        """Replace in-memory map from DB rows."""
        new_map: dict[str, CachedSkuState] = {}
        for row in rows:
            sku = row.get("sku")
            if not sku:
                continue
            last_hist = row.get("last_price_history_at")
            if isinstance(last_hist, datetime) and last_hist.tzinfo is None:
                last_hist = last_hist.replace(tzinfo=timezone.utc)
            new_map[str(sku)] = CachedSkuState(
                product_id=int(row["id"]),
                price_hash=row.get("price_hash"),
                meta_hash=row.get("meta_hash"),
                catalog_status=str(row.get("catalog_status") or "active"),
                last_price_history_at=last_hist,
            )
        with self._lock:
            self._by_sku = new_map
            return len(self._by_sku)

    def get(self, sku: str) -> CachedSkuState | None:
        with self._lock:
            return self._by_sku.get(sku)

    def update(self, sku: str, state: CachedSkuState) -> None:
        with self._lock:
            self._by_sku[sku] = state

    def mark_snapshot_recorded(self, skus: Iterable[str], recorded_at: datetime) -> None:
        with self._lock:
            for sku in skus:
                st = self._by_sku.get(sku)
                if st is not None:
                    st.last_price_history_at = recorded_at

    def mark_status(self, skus: Iterable[str], catalog_status: str) -> None:
        with self._lock:
            for sku in skus:
                st = self._by_sku.get(sku)
                if st is not None:
                    st.catalog_status = catalog_status

    def classify(
        self,
        sku: str,
        new_price_hash: str,
        new_meta_hash: str,
        *,
        now: datetime | None = None,
        snapshot_interval_days: int = 7,
    ) -> ChangeKind:
        """Classify an incoming listing item in O(1) against RAM state."""
        ref_now = now or datetime.now(timezone.utc)
        if ref_now.tzinfo is None:
            ref_now = ref_now.replace(tzinfo=timezone.utc)

        with self._lock:
            existing = self._by_sku.get(sku)
            if existing is None:
                return "new"

            if existing.catalog_status != "active":
                return "resurrected"

            price_diff = existing.price_hash != new_price_hash
            meta_diff = existing.meta_hash != new_meta_hash
            if price_diff and meta_diff:
                return "both_changed"
            if price_diff:
                return "price_changed"
            if meta_diff:
                return "meta_changed"

            if snapshot_interval_days > 0:
                last_hist = existing.last_price_history_at
                if last_hist is None or (ref_now - last_hist) >= timedelta(days=snapshot_interval_days):
                    return "unchanged_needs_snapshot"

            return "unchanged"
