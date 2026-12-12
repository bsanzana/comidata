"""Parallel CDN image downloader lane."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import httpx

from worker.config import WorkerConfig
from worker.db_repo import WorkerRepository

logger = logging.getLogger("worker.images")


def _download_one(
    client: httpx.Client,
    repo: WorkerRepository,
    base_dir: Path,
    item: dict,
) -> None:
    image_id = int(item["id"])
    supermarket = item["supermarket_slug"]
    sku = item["sku"]
    pos = int(item["position"])
    url = item["source_url"]

    ext = Path(urlparse(url).path).suffix or ".jpg"
    if len(ext) > 5:
        ext = ".jpg"
    rel_path = Path(supermarket) / sku / f"img_{pos}{ext}"
    dest = base_dir / rel_path
    dest.parent.mkdir(parents=True, exist_ok=True)

    try:
        if not dest.exists() or dest.stat().st_size == 0:
            resp = client.get(url, timeout=20.0, follow_redirects=True)
            resp.raise_for_status()
            dest.write_bytes(resp.content)
        repo.mark_image_downloaded(image_id, rel_path.as_posix())
        repo.update_worker_status(
            "image_lane",
            "running",
            f"Downloaded {sku} img_{pos}",
            items_delta=1,
            current_product_id=int(item["product_id"]),
        )
    except Exception as exc:
        logger.warning("Failed downloading image %s (%s): %s", image_id, url, exc)
        repo.mark_image_failed(image_id)
        repo.record_pipeline_event(
            "image_lane",
            "image_failed",
            f"Error descargando img_{pos} ({sku})",
            product_id=int(item["product_id"]),
            sku=sku,
        )
    finally_status = repo.finalize_product_image_download(int(item["product_id"]))
    if finally_status == "images_unavailable":
        repo.record_pipeline_event(
            "image_lane",
            "images_unavailable",
            f"Todas las imágenes fallaron ({sku})",
            product_id=int(item["product_id"]),
            sku=sku,
        )


def run_image_lane(repo: WorkerRepository, cfg: WorkerConfig, stop_event: threading.Event) -> None:
    """Continuously download pending product images in parallel."""
    cfg.image_dir.mkdir(parents=True, exist_ok=True)
    repo.update_worker_status("image_lane", "running", "Idle")

    with httpx.Client(headers={"User-Agent": "Mozilla/5.0"}) as client:
        with ThreadPoolExecutor(max_workers=cfg.image_workers) as pool:
            while not stop_event.is_set():
                batch = repo.claim_pending_images(limit=cfg.image_workers * 2)
                if not batch:
                    repo.update_worker_status("image_lane", "idle", "Waiting for images")
                    stop_event.wait(cfg.idle_poll_s)
                    continue

                futures = [
                    pool.submit(_download_one, client, repo, cfg.image_dir, item)
                    for item in batch
                ]
                for fut in futures:
                    fut.result()
