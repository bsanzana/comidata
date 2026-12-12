"""CLI scraper for Jumbo.cl built on Scrapling and JumboAdapter."""

from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from parsers import BlockDetectedError, ProductRecord
from scraping_strategy import SmartScraplingClient
from supermarkets import JumboAdapter

DEFAULT_URL = "https://www.jumbo.cl/busqueda?ft=lacteos"


def polite_sleep(base_delay: float, jitter: float = 1.5) -> None:
    """Sleep for a safe randomized interval between requests."""
    if base_delay <= 0:
        return
    wait_s = base_delay + random.uniform(0.0, max(0.0, jitter))
    time.sleep(wait_s)


def scrape_jumbo(
    url: str,
    mode: str = "auto",
    limit: int = 1,
    delay: float = 3.0,
    fetch_details: bool = False,
    headless: bool = True,
    user_data_dir: str | None = None,
    adaptive: bool = True,
    timeout_s: float = 25.0,
    cache_ttl_s: int = 3600,
    use_cache: bool = True,
    cache_db_path: str | Path | None = Path("data/http_cache_jumbo.sqlite"),
) -> dict[str, Any]:
    """Run a controlled scrape against Jumbo.cl and return structured results."""
    adapter = JumboAdapter()
    products: list[ProductRecord] = []
    warnings: list[str] = []

    effective_ttl = cache_ttl_s if use_cache else 0
    client_ctx = SmartScraplingClient(
        mode=mode,
        headless=headless,
        user_data_dir=user_data_dir or adapter.user_data_dir,
        cache_db_path=cache_db_path,
        cache_ttl_s=effective_ttl,
        timeout_s=timeout_s,
        adaptive=adaptive,
        warmup_url=adapter.warmup_url,
        cookie_domain=adapter.cookie_domain,
        pdp_path_marker=adapter.pdp_path_marker,
        block_detector=adapter.detect_block,
        is_hydrated_fn=adapter.is_hydrated,
    )

    with client_ctx as client:
        listing_page = client.fetch(url, use_cache=use_cache)
        products = adapter.extract_search_products(listing_page, limit=limit, adaptive=adaptive)

        if fetch_details and products:
            for product in products:
                if not product.url:
                    product.details_status = "missing_url"
                    continue
                polite_sleep(delay)
                try:
                    detail_page = client.fetch(product.url, use_cache=False)
                    status = int(getattr(detail_page, "status", 200) or 200)
                    if status in (404, 410):
                        product.details_status = f"http_{status}"
                        warnings.append(f"Ficha {product.sku or product.name} devolvió HTTP {status}")
                        continue
                    adapter.extract_product_details(detail_page, record=product)
                except BlockDetectedError as exc:
                    product.details_status = f"blocked: {exc}"
                    warnings.append(
                        f"Bloqueo anti-bot al consultar detalle de {product.sku or product.name}: {exc}"
                    )
                    break

    return {
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "source_url": url,
        "mode": mode,
        "requested_limit": limit,
        "count": len(products),
        "warnings": warnings,
        "products": [p.to_dict() for p in products],
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scraper de Jumbo.cl con Scrapling")
    parser.add_argument("--url", default=DEFAULT_URL, help="URL inicial de categoría o búsqueda")
    parser.add_argument("--query", default=None, help="Término de búsqueda (sobreescribe --url)")
    parser.add_argument("--mode", choices=("auto", "http", "browser"), default="auto", help="Motor de Scrapling")
    parser.add_argument("--limit", type=int, default=1, help="Cantidad máxima de productos a extraer")
    parser.add_argument("--delay", type=float, default=3.0, help="Pausa base en segundos entre peticiones")
    parser.add_argument("--details", action="store_true", help="Entrar a la ficha del producto (EAN + tabla nutricional)")
    parser.add_argument("--headful", action="store_true", help="Mostrar navegador en modo browser")
    parser.add_argument("--user-data-dir", default=None, help="Carpeta de perfil persistente en modo browser")
    parser.add_argument("--no-adaptive", action="store_true", help="Desactivar selectores adaptativos de Scrapling")
    parser.add_argument("--cache-ttl", type=int, default=3600, help="TTL en segundos del caché SQLite local")
    parser.add_argument("--no-cache", action="store_true", help="Desactivar caché SQLite local")
    parser.add_argument("--output", default="output/jumbo_productos.json", help="Ruta del archivo JSON de salida")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    adapter = JumboAdapter()
    target_url = adapter.build_search_url(args.query) if args.query else (args.url or DEFAULT_URL)

    try:
        payload = scrape_jumbo(
            url=target_url,
            mode=args.mode,
            limit=args.limit,
            delay=args.delay,
            fetch_details=args.details,
            headless=not args.headful,
            user_data_dir=args.user_data_dir,
            adaptive=not args.no_adaptive,
            cache_ttl_s=args.cache_ttl,
            use_cache=not args.no_cache,
        )
    except BlockDetectedError as exc:
        print(f"[BLOQUEO ANTI-BOT] {exc}")
        return 2

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Guardados {payload['count']} producto(s) en {out_path}")
    for warn in payload["warnings"]:
        print(f"[AVISO] {warn}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
