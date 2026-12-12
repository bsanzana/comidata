"""Unit tests for the open-source Scrapling strategy engine and direct structured nutrition extraction."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from scrapling import Selector
from scrapling.fetchers import FetcherSession

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parsers import BlockDetectedError, ProductRecord, extract_product_details
from scraper import parse_args
from scraping_strategy import (
    ChileanHeaderBuilder,
    CookieStore,
    SQLiteResponseCache,
    SmartScraplingClient,
    TransientFetchError,
    is_page_hydrated,
)
from worker.db_repo import WorkerRepository
from worker.nutrition_parser import parse_nutrition_from_structured


def test_chilean_header_builder_es_cl_and_referer_chain():
    builder = ChileanHeaderBuilder(base_referer="https://www.lider.cl/")

    # 1. Navigate from home to search listing
    search_url = "https://www.lider.cl/search?q=lacteos"
    h_search = builder.build_headers(search_url)
    assert "es-CL" in h_search["Accept-Language"]
    assert h_search["Referer"] == "https://www.lider.cl/"
    assert h_search["Sec-Fetch-Site"] == "same-origin"
    assert h_search["Sec-Fetch-Mode"] == "navigate"
    assert h_search["Sec-Fetch-Dest"] == "document"

    # 2. Navigate from search listing to product detail /ip/...
    prod_url_1 = "https://www.lider.cl/ip/leche-entera/001"
    h_prod_1 = builder.build_headers(prod_url_1)
    assert h_prod_1["Referer"] == search_url
    assert h_prod_1["Sec-Fetch-Site"] == "same-origin"

    # 3. Navigate to a second product detail from the same search listing
    prod_url_2 = "https://www.lider.cl/ip/yogurt-natural/002"
    h_prod_2 = builder.build_headers(prod_url_2)
    assert h_prod_2["Referer"] == search_url


def test_sqlite_response_cache_hit_miss_expiry_and_no_block_caching(tmp_path: Path):
    db_file = tmp_path / "cache.sqlite"
    cache = SQLiteResponseCache(db_path=db_file, ttl_s=60)

    url = "https://www.lider.cl/search?q=leche"
    assert cache.get(url) is None

    valid_html = (
        '<html><head><title>Lider</title></head><body>'
        '<script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"pageProps":{"initialData":{}}}}'
        "</script></body></html>"
    )
    assert cache.set(url, valid_html, status=200) is True
    cached_page = cache.get(url)
    assert cached_page is not None
    assert cached_page.css("title::text").get() == "Lider"

    # Blocked pages must never be cached
    blocked_url = "https://www.lider.cl/search?q=blocked"
    blocked_html = "<html><head><title>Robot or human?</title></head><body>px-captcha</body></html>"
    assert cache.set(blocked_url, blocked_html, status=200) is False
    assert cache.get(blocked_url) is None

    # Non-200 responses must never be cached
    err_url = "https://www.lider.cl/search?q=err"
    assert cache.set(err_url, valid_html, status=503) is False
    assert cache.get(err_url) is None

    # Expired entries should miss and be purged automatically on subsequent writes
    short_cache = SQLiteResponseCache(db_path=db_file, ttl_s=1)
    exp_url = "https://www.lider.cl/search?q=exp"
    never_queried_url = "https://www.lider.cl/search?q=stale"
    short_cache.set(exp_url, valid_html, status=200)
    short_cache.set(never_queried_url, valid_html, status=200)
    time.sleep(1.1)
    assert short_cache.get(exp_url) is None

    fresh_url = "https://www.lider.cl/search?q=fresh"
    short_cache.set(fresh_url, valid_html, status=200)
    with short_cache._connect() as conn:
        remaining_urls = {r[0] for r in conn.execute("SELECT url FROM http_cache").fetchall()}
    assert never_queried_url not in remaining_urls
    assert fresh_url in remaining_urls


def test_cookie_store_persistence_and_fetcher_session_application(tmp_path: Path):
    cookie_file = tmp_path / "cookies.json"
    store = CookieStore(cookie_file=cookie_file)

    assert store.load() == {}
    store.save({"session_id": "abc123", "store_locale": "es_CL"})
    assert store.load() == {"session_id": "abc123", "store_locale": "es_CL"}

    with FetcherSession() as session:
        applied = store.apply_to_session(session, domain=".lider.cl")
        assert applied == 2
        curl_cookies = dict(session._curl_session.cookies)
        assert curl_cookies.get("session_id") == "abc123"
        assert curl_cookies.get("store_locale") == "es_CL"

        # Add a new cookie inside the session and verify extract_from_session saves it
        session._curl_session.cookies.set("cart_id", "xyz789", domain=".lider.cl")
        extracted = store.extract_from_session(session)
        assert extracted.get("cart_id") == "xyz789"

    reloaded = store.load()
    assert reloaded.get("cart_id") == "xyz789"
    assert reloaded.get("session_id") == "abc123"


def test_smart_client_auto_mode_fallback_on_unhydrated_html(tmp_path: Path):
    unhydrated_html = "<html><head><title>Lider</title></head><body><div id='__next'></div></body></html>"
    hydrated_payload = {
        "props": {
            "pageProps": {
                "initialData": {
                    "searchResult": {
                        "itemStacks": [{"items": [{"id": "101", "name": "Leche Colun 1L", "price": 1290}]}]
                    }
                }
            }
        }
    }
    hydrated_html = (
        f"<html><head><title>Lider</title></head><body>"
        f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(hydrated_payload)}</script>'
        f"</body></html>"
    )

    unhydrated_page = Selector(unhydrated_html, url="https://www.lider.cl/search?q=lacteos")
    hydrated_page = Selector(hydrated_html, url="https://www.lider.cl/search?q=lacteos")

    assert is_page_hydrated(unhydrated_page) is False
    assert is_page_hydrated(hydrated_page) is True

    mock_http_session = MagicMock()
    mock_http_session.__enter__.return_value = mock_http_session
    mock_http_session.get.return_value = unhydrated_page

    mock_browser_session = MagicMock()
    mock_browser_session.__enter__.return_value = mock_browser_session
    mock_browser_session.fetch.return_value = hydrated_page

    with SmartScraplingClient(
        mode="auto",
        user_data_dir=tmp_path / "profile",
        cache_db_path=tmp_path / "cache.sqlite",
        cache_ttl_s=3600,
        warmup=False,
        http_session_factory=lambda: mock_http_session,
        browser_session_factory=lambda: mock_browser_session,
    ) as client:
        result_page = client.fetch("https://www.lider.cl/search?q=lacteos")
        assert is_page_hydrated(result_page) is True
        mock_http_session.get.assert_called_once()
        mock_browser_session.fetch.assert_called_once()
        # Browser fallback must preserve the Referer chain (not lose Referer due to premature HTTP update)
        browser_kwargs = mock_browser_session.fetch.call_args.kwargs
        assert browser_kwargs["google_search"] is False
        assert browser_kwargs["extra_headers"]["Referer"] == "https://www.lider.cl/"


def test_smart_client_stops_immediately_on_block_detected_without_retry_or_fallback(tmp_path: Path):
    blocked_html = "<html><head><title>Robot or human?</title></head><body>Verify you are human</body></html>"
    blocked_page = Selector(blocked_html, url="https://www.lider.cl/blocked")

    mock_http_session = MagicMock()
    mock_http_session.__enter__.return_value = mock_http_session
    mock_http_session.get.return_value = blocked_page
    mock_http_session._curl_session.cookies = {"_pxhd": "poisoned_block_cookie"}

    mock_browser_session = MagicMock()
    mock_browser_session.__enter__.return_value = mock_browser_session

    profile_dir = tmp_path / "profile"
    with SmartScraplingClient(
        mode="auto",
        user_data_dir=profile_dir,
        cache_db_path=tmp_path / "cache.sqlite",
        cache_ttl_s=3600,
        max_retries=3,
        warmup=False,
        http_session_factory=lambda: mock_http_session,
        browser_session_factory=lambda: mock_browser_session,
    ) as client:
        with pytest.raises(BlockDetectedError):
            client.fetch("https://www.lider.cl/search?q=lacteos")

        # Must NOT retry via tenacity and must NOT fall back to StealthySession on BlockDetectedError
        assert mock_http_session.get.call_count == 1
        assert mock_browser_session.fetch.call_count == 0

    # Poisoned cookies from a blocked response must NOT be persisted on context exit
    assert not (profile_dir / "cookies.json").exists()


def test_smart_client_tenacity_retries_transient_503_then_succeeds(tmp_path: Path):
    hydrated_html = (
        '<html><body><script id="__NEXT_DATA__" type="application/json">'
        '{"props":{"pageProps":{"initialData":{}}}}'
        "</script></body></html>"
    )
    page_503 = Selector("<html><body>Service Unavailable</body></html>", url="https://www.lider.cl/ip/test/1")
    page_503.status = 503
    page_200 = Selector(hydrated_html, url="https://www.lider.cl/ip/test/1")
    page_200.status = 200

    mock_http_session = MagicMock()
    mock_http_session.__enter__.return_value = mock_http_session
    mock_http_session.get.side_effect = [page_503, page_200]

    with SmartScraplingClient(
        mode="http",
        user_data_dir=tmp_path / "profile",
        cache_db_path=tmp_path / "cache.sqlite",
        max_retries=3,
        retry_min_wait_s=0.01,
        retry_max_wait_s=0.02,
        warmup=False,
        http_session_factory=lambda: mock_http_session,
    ) as client:
        page = client.fetch("https://www.lider.cl/ip/test/1")
        assert getattr(page, "status", 200) == 200
        assert mock_http_session.get.call_count == 2


def test_direct_nutrition_extraction_from_html_and_next_data_skips_ocr():
    # 1. HTML table extracted by Scrapling
    html = """
    <html>
      <head><title>Leche Entera Colun 1 L</title></head>
      <body>
        <section>
          <h2>Información nutricional</h2>
          <table>
            <thead><tr><th>Nutriente</th><th>Por 100 ml</th><th>Por porción</th></tr></thead>
            <tbody>
              <tr><td>Porción</td><td>1 vaso (200 ml)</td><td>200 ml</td></tr>
              <tr><td>Porciones por envase</td><td>5</td><td>5</td></tr>
              <tr><td>Energía (kcal)</td><td>61</td><td>122</td></tr>
              <tr><td>Proteínas (g)</td><td>3,1</td><td>6,2</td></tr>
              <tr><td>Grasas Totales (g)</td><td>3,0</td><td>6,0</td></tr>
              <tr><td>Grasas Saturadas (g)</td><td>1,9</td><td>3,8</td></tr>
              <tr><td>Hidratos de Carbono disponibles (g)</td><td>4,6</td><td>9,2</td></tr>
              <tr><td>Azúcares totales (g)</td><td>4,6</td><td>9,2</td></tr>
              <tr><td>Sodio (mg)</td><td>45</td><td>90</td></tr>
            </tbody>
          </table>
        </section>
      </body>
    </html>
    """
    page = Selector(html, url="https://www.lider.cl/ip/leche-entera/001")
    record = extract_product_details(page, record=ProductRecord(sku="001", name="Leche Entera Colun 1 L", price_current=1150))
    parsed = parse_nutrition_from_structured(record.nutrition_facts)
    assert parsed is not None
    assert parsed["serving_size_value"] == 200.0
    assert parsed["serving_size_unit"] == "ml"
    assert parsed["servings_per_container"] == 5.0
    assert parsed["energy_kcal_per_100"] == 61.0
    assert parsed["protein_g_per_100"] == 3.1
    assert parsed["total_fat_g_per_100"] == 3.0
    assert parsed["saturated_fat_g_per_100"] == 1.9
    assert parsed["carbs_g_per_100"] == 4.6
    assert parsed["sugars_g_per_100"] == 4.6
    assert parsed["sodium_mg_per_100"] == 45.0
    assert parsed["energy_kcal_per_serving"] == 122.0
    assert parsed["protein_g_per_serving"] == 6.2
    assert parsed["total_fat_g_per_serving"] == 6.0
    assert parsed["saturated_fat_g_per_serving"] == 3.8
    assert parsed["carbs_g_per_serving"] == 9.2
    assert parsed["sugars_g_per_serving"] == 9.2
    assert parsed["sodium_mg_per_serving"] == 90.0

    # 2. __NEXT_DATA__ idml.nutritionFacts structure
    next_nutrition = {
        "servingInfo": {"servingSize": "1 pote (125 g)", "servingsPerContainer": "1"},
        "nutrients": [
            {"name": "Energía (kcal)", "per100g": "89 kcal", "perServing": "111 kcal"},
            {"name": "Proteínas (g)", "per100g": "8,4 g", "perServing": "10,5 g"},
            {"name": "Grasas Totales (g)", "per100g": "2,1 g", "perServing": "2,6 g"},
            {"name": "Sodio (mg)", "per100g": "52 mg", "perServing": "65 mg"},
        ],
    }
    parsed_next = parse_nutrition_from_structured(next_nutrition)
    assert parsed_next is not None
    assert parsed_next["serving_size_value"] == 125.0
    assert parsed_next["serving_size_unit"] == "g"
    assert parsed_next["energy_kcal_per_100"] == 89.0
    assert parsed_next["protein_g_per_100"] == 8.4
    assert parsed_next["total_fat_g_per_100"] == 2.1
    assert parsed_next["sodium_mg_per_100"] == 52.0
    assert parsed_next["energy_kcal_per_serving"] == 111.0
    assert parsed_next["protein_g_per_serving"] == 10.5
    assert parsed_next["total_fat_g_per_serving"] == 2.6
    assert parsed_next["sodium_mg_per_serving"] == 65.0

    # 3. Verify WorkerRepository.save_product_details saves directly with source='html_structured' and ocr_status='done'
    repo = WorkerRepository.__new__(WorkerRepository)
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_cur.fetchone.return_value = {"net_content_value": 1000.0, "price_current": 1150}
    mock_conn.cursor.return_value.__enter__.return_value = mock_cur
    repo.pool = MagicMock()
    repo.pool.connection.return_value.__enter__.return_value = mock_conn

    record.images = ["https://www.lider.cl/img1.jpg", "https://www.lider.cl/img2.jpg"]
    repo.save_product_details(42, record)

    executed_queries = [call.args[0] for call in mock_cur.execute.call_args_list]
    assert any("UPDATE products" in q for q in executed_queries)
    nf_calls = [call for call in mock_cur.execute.call_args_list if "INSERT INTO nutrition_facts" in call.args[0]]
    assert nf_calls
    insert_params = nf_calls[0].args[1]
    assert insert_params[1] == "html_structured"
    # Gallery images are still queued for display, while ocr_status='done' skips OCR
    assert any("INSERT INTO product_images" in q for q in executed_queries)
    update_calls = [call for call in mock_cur.execute.call_args_list if "UPDATE products" in call.args[0]]
    assert update_calls
    assert "done" in update_calls[0].args[1]


def test_structured_nutrition_edge_cases_zero_values_headerless_tables_and_per_serving_first():
    # 1. HTML table WITHOUT <thead> where "1 Porción" column precedes "100 ml" and "Porción" has "-" in 100 ml column
    html_no_thead = """
    <html>
      <body>
        <div>
          <h3>Información Nutricional</h3>
          <table>
            <tr><th>Nutriente</th><th>1 Porción</th><th>100 ml</th></tr>
            <tr><td>Porción</td><td>1 vaso (200 ml)</td><td>-</td></tr>
            <tr><td>Porciones por envase</td><td>5</td><td>-</td></tr>
            <tr><td>Energía (kcal)</td><td>122</td><td>61</td></tr>
            <tr><td>Proteínas (g)</td><td>6,2</td><td>3,1</td></tr>
            <tr><td>Grasas Totales (g)</td><td>0</td><td>0</td></tr>
          </table>
        </div>
      </body>
    </html>
    """
    page = Selector(html_no_thead, url="https://www.lider.cl/ip/leche-descremada/002")
    rec = extract_product_details(page)
    parsed_html = parse_nutrition_from_structured(rec.nutrition_facts)
    assert parsed_html is not None
    assert parsed_html["serving_size_text"] == "1 vaso (200 ml)"
    assert parsed_html["serving_size_value"] == 200.0
    assert parsed_html["serving_size_unit"] == "ml"
    assert parsed_html["servings_per_container"] == 5.0
    assert parsed_html["energy_kcal_per_100"] == 61.0
    assert parsed_html["protein_g_per_100"] == 3.1
    assert parsed_html["total_fat_g_per_100"] == 0.0

    # 2. __NEXT_DATA__ idml.nutritionFacts with numeric 0 / 0.0, nested per100g dicts, and per-serving before per-100g
    complex_idml = {
        "caloriesPerServing": 150,
        "servingInfo": {
            "values": [
                {"name": "Serving Size", "value": "150 g"},
                {"name": "Servings Per Container", "value": "4"},
            ]
        },
        "keyNutrients": [
            {
                "name": "Energía (kcal)",
                "values": [
                    {"header": "1 Porción", "value": "135"},
                    {"header": "100 g", "value": "90"},
                ],
            },
            {
                "name": "Proteínas (g)",
                "perServing": {"amount": "15,0 g"},
                "per100g": {"amount": "10,0 g"},
            },
            {
                "name": "Grasas Totales (g)",
                "perServing": 1.5,
                "per100g": 0.0,
            },
            {
                "name": "Azúcares totales (g)",
                "perServing": 3,
                "per100g": 0,
            },
        ],
    }
    parsed_idml = parse_nutrition_from_structured(complex_idml)
    assert parsed_idml is not None
    assert parsed_idml["serving_size_value"] == 150.0
    assert parsed_idml["serving_size_unit"] == "g"
    assert parsed_idml["servings_per_container"] == 4.0
    assert parsed_idml["energy_kcal_per_100"] == 90.0
    assert parsed_idml["protein_g_per_100"] == 10.0
    assert parsed_idml["total_fat_g_per_100"] == 0.0
    assert parsed_idml["sugars_g_per_100"] == 0.0
    assert parsed_idml["energy_kcal_per_serving"] == 135.0
    assert parsed_idml["protein_g_per_serving"] == 15.0
    assert parsed_idml["total_fat_g_per_serving"] == 1.5
    assert parsed_idml["sugars_g_per_serving"] == 3.0

    # 3. Structured table with ONLY per-serving values + serving size -> auto-computes *_per_100
    only_serving_structured = {
        "servingInfo": {"servingSize": "1 porción (50 g)", "servingsPerContainer": "10"},
        "nutrients": [
            {"name": "Energía (kcal)", "perServing": "200 kcal"},
            {"name": "Proteínas (g)", "perServing": "12,5 g"},
        ],
    }
    parsed_only_srv = parse_nutrition_from_structured(only_serving_structured)
    assert parsed_only_srv is not None
    assert parsed_only_srv["serving_size_value"] == 50.0
    assert parsed_only_srv["protein_g_per_serving"] == 12.5
    assert parsed_only_srv["protein_g_per_100"] == 25.0
    assert parsed_only_srv["energy_kcal_per_serving"] == 200.0
    assert parsed_only_srv["energy_kcal_per_100"] == 400.0


def test_cli_parse_args_supports_auto_mode_and_cache_flags():
    args = parse_args(["--query", "yogurt", "--mode", "auto", "--cache-ttl", "1800", "--no-cache"])
    assert args.query == "yogurt"
    assert args.mode == "auto"
    assert args.cache_ttl == 1800
    assert args.no_cache is True
    assert not hasattr(args, "parallax_api_key")
