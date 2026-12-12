"""Sequential rate-limited Scrapling lane for discovery, details, and price refresh."""

from __future__ import annotations

import logging
import random
import threading
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode, urlparse, urlunparse, parse_qs

from parsers import BlockDetectedError, ProductRecord, parse_net_content
from scraping_strategy import SmartScraplingClient, TransientFetchError
from supermarkets import LiderAdapter, SupermarketAdapter
from worker.config import WorkerConfig
from worker.db_repo import WorkerRepository
from worker.listing_cache import (
    CachedSkuState,
    ListingMemoryCache,
    compute_meta_hash,
    compute_price_hash,
)

logger = logging.getLogger("worker.scraper")


def _build_client(cfg: WorkerConfig, adapter: SupermarketAdapter) -> SmartScraplingClient:
    profile_dir = cfg.browser_profile_dir if adapter.slug == "lider" else cfg.browser_profile_dir.parent / adapter.user_data_dir
    cache_path = cfg.http_cache_path.parent / adapter.cache_db_name
    return SmartScraplingClient(
        mode=cfg.scraper_mode,
        headless=True,
        user_data_dir=profile_dir,
        cache_db_path=cache_path,
        cache_ttl_s=cfg.http_cache_ttl_s,
        timeout_s=25.0,
        adaptive=True,
        warmup_url=adapter.warmup_url,
        cookie_domain=adapter.cookie_domain,
        pdp_path_marker=adapter.pdp_path_marker,
        block_detector=adapter.detect_block,
        is_hydrated_fn=adapter.is_hydrated,
    )


def _page_url(base_url: str, page_num: int) -> str:
    if page_num <= 1:
        return base_url
    parsed = urlparse(base_url)
    qs = parse_qs(parsed.query)
    qs["page"] = [str(page_num)]
    return urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))


def _discover_category(
    client: SmartScraplingClient,
    repo: WorkerRepository,
    cfg: WorkerConfig,
    cat: dict[str, Any],
    stop_event: threading.Event,
    adapter: SupermarketAdapter,
    worker_name: str,
    cache: ListingMemoryCache,
) -> None:
    start_url = cat["start_url"] or adapter.build_search_url(cat["search_query"] or "")
    cat_id = int(cat["id"])
    supermarket_id = int(cat["supermarket_id"])
    slug = cat["slug"]

    page_num = 1
    max_page = 1
    seen_skus: set[str] = set()
    completed_cleanly = True
    skipped_unchanged_total = 0
    upserted_total = 0

    while page_num <= max_page and not stop_event.is_set():
        target = adapter.build_page_url(start_url, page_num)
        repo.update_worker_status(worker_name, "discovering", f"{slug} page {page_num}/{max_page}")
        try:
            page = client.fetch(target)
        except Exception:
            completed_cleanly = False
            raise
        products = adapter.extract_search_products(page, limit=None, adaptive=True)
        if page_num == 1:
            pag = adapter.extract_search_pagination(page)
            max_page = min(pag["max_page"], 25)  # safety cap per category

        now = datetime.now(timezone.utc)
        unchanged_skus: list[str] = []
        snapshot_skus: list[str] = []

        for rec in products:
            if not rec.sku or not rec.name:
                continue
            seen_skus.add(rec.sku)
            net_val, net_unit = parse_net_content(rec.name, rec.unit_price, price_current=rec.price_current)
            p_curr = int(rec.price_current) if rec.price_current is not None and rec.price_current > 0 else None
            p_norm = int(rec.price_normal) if rec.price_normal is not None and rec.price_normal > 0 else p_curr
            p_hash = compute_price_hash(p_curr, p_norm, rec.in_stock)
            m_hash = compute_meta_hash(rec.name, net_val, net_unit, rec.url, rec.image_url)

            change = cache.classify(
                rec.sku,
                p_hash,
                m_hash,
                now=now,
                snapshot_interval_days=cfg.price_snapshot_days,
            )
            if change == "unchanged":
                unchanged_skus.append(rec.sku)
                continue
            if change == "unchanged_needs_snapshot":
                unchanged_skus.append(rec.sku)
                snapshot_skus.append(rec.sku)
                continue

            pid = repo.upsert_listing_product(supermarket_id, slug, rec)
            if pid is not None:
                upserted_total += 1
                prev = cache.get(rec.sku)
                last_hist = now if (p_curr is not None and change in ("new", "price_changed", "both_changed")) else (
                    prev.last_price_history_at if prev else None
                )
                cache.update(
                    rec.sku,
                    CachedSkuState(
                        product_id=pid,
                        price_hash=p_hash,
                        meta_hash=m_hash,
                        catalog_status="active",
                        last_price_history_at=last_hist,
                    ),
                )

        if unchanged_skus:
            repo.batch_touch_unchanged_skus(supermarket_id, unchanged_skus)
            skipped_unchanged_total += len(unchanged_skus)
        if snapshot_skus:
            inserted = repo.record_periodic_price_snapshots(
                supermarket_id,
                snapshot_skus,
                snapshot_interval_days=cfg.price_snapshot_days,
            )
            if inserted > 0:
                cache.mark_snapshot_recorded(snapshot_skus, now)

        repo.update_worker_status(
            worker_name,
            "discovering",
            f"{slug} page {page_num}/{max_page} ({len(products)} items, {len(unchanged_skus)} sin cambios)",
            items_delta=len(products),
        )
        page_num += 1
        if page_num <= max_page:
            stop_event.wait(cfg.listing_delay_s + random.uniform(0.5, 2.0))

    if completed_cleanly and not stop_event.is_set():
        if seen_skus:
            sweep_stats = repo.finalize_category_sweep(
                supermarket_id,
                slug,
                list(seen_skus),
                delist_threshold=cfg.delist_missed_sweeps,
            )
            if sweep_stats["missing_skus"]:
                cache.mark_status(sweep_stats["missing_skus"], "missing_from_listing")
            if sweep_stats["delisted_skus"]:
                cache.mark_status(sweep_stats["delisted_skus"], "delisted")
            logger.info(
                "Sweep %s/%s complete: seen=%d upserted=%d unchanged=%d missing=%d delisted=%d",
                adapter.slug,
                slug,
                len(seen_skus),
                upserted_total,
                skipped_unchanged_total,
                sweep_stats["missing"],
                sweep_stats["delisted"],
            )
        repo.mark_category_discovered(cat_id)


def run_scraper_lane(
    repo: WorkerRepository,
    cfg: WorkerConfig,
    stop_event: threading.Event,
    adapter: SupermarketAdapter | None = None,
) -> None:
    """Run discovery, sequential detail scraping, and periodic price refresh for one supermarket."""
    active_adapter = adapter or LiderAdapter()
    worker_name = f"scraper_{active_adapter.slug}"
    backoff_s = 60
    while not stop_event.is_set():
        try:
            with _build_client(cfg, active_adapter) as client:
                while not stop_event.is_set():
                    categories = repo.get_active_categories(active_adapter.slug)
                    now = datetime.now(timezone.utc)
                    refresh_cutoff = now - timedelta(hours=cfg.price_refresh_hours)
                    discovery_paused = active_adapter.slug in cfg.pause_discovery_scrapers

                    did_work = False
                    due_categories = (
                        []
                        if discovery_paused
                        else [
                            cat
                            for cat in categories
                            if cat["last_discovered_at"] is None or cat["last_discovered_at"] < refresh_cutoff
                        ]
                    )
                    if due_categories:
                        sup_id = int(due_categories[0]["supermarket_id"])
                        listing_cache = ListingMemoryCache()
                        loaded = listing_cache.load(repo.load_supermarket_hash_map(sup_id))
                        logger.info("Loaded %d SKUs into RAM hash cache for %s", loaded, active_adapter.slug)
                        for cat in due_categories:
                            if stop_event.is_set():
                                break
                            _discover_category(
                                client,
                                repo,
                                cfg,
                                cat,
                                stop_event,
                                active_adapter,
                                worker_name,
                                listing_cache,
                            )
                            did_work = True
                        if not stop_event.is_set():
                            try:
                                repo.refresh_benchmarks()
                            except Exception as exc:
                                logger.debug("Benchmark refresh skipped: %s", exc)

                    if categories:
                        supermarket_id = int(categories[0]["supermarket_id"])
                        pending = repo.claim_pending_detail_product(supermarket_id)
                        if pending:
                            did_work = True
                            prod_id = int(pending["id"])
                            sku = pending["sku"]
                            prod_name = pending.get("name")
                            repo.update_worker_status(
                                worker_name,
                                "scraping_details",
                                f"Fetching {sku}",
                                current_product_id=prod_id,
                            )
                            repo.record_pipeline_event(
                                worker_name,
                                "fetching_detail",
                                f"Abriendo ficha de detalle ({sku})",
                                product_id=prod_id,
                                sku=sku,
                                product_name=prod_name,
                            )
                            handled_terminal = False
                            try:
                                try:
                                    detail_page = client.fetch(pending["url"], use_cache=False)
                                except TransientFetchError as exc:
                                    if exc.status_code == 429:
                                        cooldown_until = datetime.now(timezone.utc) + timedelta(seconds=backoff_s)
                                        logger.warning("HTTP 429 on %s, backing off %ss", sku, backoff_s)
                                        repo.update_worker_status(
                                            worker_name,
                                            "paused_rate_limit",
                                            f"HTTP 429 on {sku}, waiting {backoff_s}s",
                                            cooldown_until=cooldown_until,
                                        )
                                        repo.record_pipeline_event(
                                            worker_name,
                                            "rate_limit",
                                            f"HTTP 429, pausa de {backoff_s}s",
                                            product_id=prod_id,
                                            sku=sku,
                                            product_name=prod_name,
                                        )
                                        stop_event.wait(backoff_s)
                                        backoff_s = min(backoff_s * 2, 600)
                                        continue
                                    new_status = repo.schedule_detail_retry(prod_id, str(exc))
                                    handled_terminal = True
                                    repo.record_pipeline_event(
                                        worker_name,
                                        "detail_retry",
                                        f"Error transitorio ({new_status}): {str(exc)[:120]}",
                                        product_id=prod_id,
                                        sku=sku,
                                        product_name=prod_name,
                                    )
                                    continue

                                status_code = int(getattr(detail_page, "status", 200) or 200)
                                if status_code == 429:
                                    cooldown_until = datetime.now(timezone.utc) + timedelta(seconds=backoff_s)
                                    logger.warning("HTTP 429 on %s, backing off %ss", sku, backoff_s)
                                    repo.update_worker_status(
                                        worker_name,
                                        "paused_rate_limit",
                                        f"HTTP 429 on {sku}, waiting {backoff_s}s",
                                        cooldown_until=cooldown_until,
                                    )
                                    repo.record_pipeline_event(
                                        worker_name,
                                        "rate_limit",
                                        f"HTTP 429, pausa de {backoff_s}s",
                                        product_id=prod_id,
                                        sku=sku,
                                        product_name=prod_name,
                                    )
                                    stop_event.wait(backoff_s)
                                    backoff_s = min(backoff_s * 2, 600)
                                    continue

                                if status_code in (404, 410):
                                    if client.cache is not None:
                                        client.cache.invalidate(pending["url"])
                                    repo.mark_detail_invalid(prod_id, f"HTTP {status_code}", mark_delisted=True)
                                    handled_terminal = True
                                    repo.record_pipeline_event(
                                        worker_name,
                                        "detail_invalid",
                                        f"Ficha no encontrada (HTTP {status_code} · delisted)",
                                        product_id=prod_id,
                                        sku=sku,
                                        product_name=prod_name,
                                    )
                                    continue

                                backoff_s = 60
                                record = active_adapter.extract_product_details(
                                    detail_page,
                                    record=ProductRecord(sku=sku, name=prod_name),
                                )
                                if record.details_status in ("sku_mismatch", "missing_sku"):
                                    if client.cache is not None:
                                        client.cache.invalidate(pending["url"])
                                    repo.mark_detail_invalid(
                                        prod_id,
                                        f"Identidad inválida: {record.details_status}",
                                        mark_delisted=(record.details_status == "missing_sku"),
                                    )
                                    handled_terminal = True
                                    repo.record_pipeline_event(
                                        worker_name,
                                        "detail_invalid",
                                        f"Ficha inválida ({record.details_status})",
                                        product_id=prod_id,
                                        sku=sku,
                                        product_name=prod_name,
                                    )
                                    continue

                                saved_ok = repo.save_product_details(prod_id, record)
                                handled_terminal = True
                                if not saved_ok:
                                    if client.cache is not None:
                                        client.cache.invalidate(pending["url"])
                                    continue
                                img_count = len(record.images or ([record.image_url] if record.image_url else []))
                                repo.record_pipeline_event(
                                    worker_name,
                                    "details_ok",
                                    f"Detalle guardado ({img_count} imgs encoladas)",
                                    product_id=prod_id,
                                    sku=sku,
                                    product_name=prod_name,
                                )
                                repo.update_worker_status(
                                    worker_name,
                                    "scraping_details",
                                    f"Saved details {sku}",
                                    items_delta=1,
                                )
                            finally:
                                if not handled_terminal:
                                    repo.release_detail_product(prod_id)

                            delay = random.uniform(cfg.detail_delay_min_s, cfg.detail_delay_max_s)
                            stop_event.wait(delay)

                    if not did_work:
                        idle_msg = (
                            "Discovery paused (queue drained)"
                            if discovery_paused
                            else "Catalog & prices up to date"
                        )
                        repo.update_worker_status(worker_name, "idle", idle_msg)
                        stop_event.wait(cfg.idle_poll_s * 4)

        except BlockDetectedError as exc:
            cooldown_until = datetime.now(timezone.utc) + timedelta(seconds=cfg.block_cooldown_s)
            logger.warning(
                "Anti-bot challenge detected on %s (%s). Pausing cleanly for %ss without evading.",
                active_adapter.slug,
                exc,
                cfg.block_cooldown_s,
            )
            repo.update_worker_status(
                worker_name,
                "paused_blocked",
                "Waiting for cooldown or manual session check",
                last_error=str(exc)[:300],
                cooldown_until=cooldown_until,
            )
            repo.record_pipeline_event(
                worker_name,
                "blocked",
                f"Bloqueo anti-bot detectado. Cooldown de {cfg.block_cooldown_s}s.",
            )
            stop_event.wait(cfg.block_cooldown_s)
        except Exception as exc:
            logger.exception("Scraper lane %s error: %s", active_adapter.slug, exc)
            repo.update_worker_status(
                worker_name,
                "error",
                "Retrying after error",
                last_error=str(exc)[:300],
            )
            stop_event.wait(30)
