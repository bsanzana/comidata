"""Unit tests for Fase 1: EAN normalization, Schema.org availability, and nutrition unit rules."""

from __future__ import annotations

from scrapling import Selector

from parsers import (
    extract_product_details,
    extract_search_products,
    normalize_gtin,
    normalize_walmart_sku_to_ean,
    parse_schema_availability,
)
from worker.nutrition_parser import (
    compute_protein_economics,
    parse_nutrition_from_structured,
)


def test_normalize_gtin_valid_invalid_and_ambiguous() -> None:
    # Valid 13-digit EAN-13
    assert normalize_gtin("7802920777542") == "7802920777542"
    # Valid 14-digit GTIN-14 with leading 0
    assert normalize_gtin("07802920777542") == "7802920777542"
    # Valid 12-digit UPC-A -> 0-prefixed 13-digit EAN-13
    assert normalize_gtin("012345678905") == "0012345678905"
    # Invalid check digit
    assert normalize_gtin("7802920777549") is None
    # Ambiguous / short / non-numeric
    assert normalize_gtin("12345") is None
    assert normalize_gtin(None) is None


def test_normalize_walmart_sku_to_ean_explicit_verified_only() -> None:
    # Verified Paso 0 pair
    assert normalize_walmart_sku_to_ean("00780292077754") == "7802920777542"
    # Unverified / ambiguous / multipack SKUs must return None
    assert normalize_walmart_sku_to_ean("00123456789012") is None
    assert normalize_walmart_sku_to_ean("00007874201709") is None
    assert normalize_walmart_sku_to_ean("03315873468543") is None
    assert normalize_walmart_sku_to_ean(None) is None


def test_parse_schema_availability_and_lider_json_ld_fallback() -> None:
    assert parse_schema_availability("https://schema.org/InStock") is True
    assert parse_schema_availability("https://schema.org/OutOfStock") is False
    assert parse_schema_availability("https://schema.org/Unknown") is None
    assert parse_schema_availability(None) is None

    html = """
    <html>
      <head>
        <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "itemListElement": [
              {
                "@type": "ListItem",
                "position": 1,
                "item": {
                  "@type": "Product",
                  "sku": "00780292077754",
                  "name": "Leche Entera 1 L",
                  "brand": {"@type": "Brand", "name": "Colun"},
                  "url": "/ip/leche/00780292077754",
                  "offers": {
                    "@type": "Offer",
                    "price": "1090",
                    "priceCurrency": "CLP",
                    "availability": "https://schema.org/OutOfStock"
                  }
                }
              }
            ]
          }
        </script>
      </head>
      <body></body>
    </html>
    """
    page = Selector(html)
    page.fetched_at = "2026-11-19T23:00:00+00:00"  # type: ignore[attr-defined]
    items = extract_search_products(page)
    assert len(items) == 1
    assert items[0].ean == "7802920777542"
    assert items[0].in_stock is False
    assert items[0].price_observed_at == "2026-11-19T23:00:00+00:00"
    assert items[0].stock_observed_at == "2026-11-19T23:00:00+00:00"


def test_dual_100_header_disambiguated_by_serving_unit() -> None:
    # Jumbo-style dual header "Por cada 100g/ml" with liquid serving "1 vaso (200 ml)" -> base_unit='ml'
    parsed = parse_nutrition_from_structured(
        {
            "headers": ["Valores medios", "Por cada 100g/ml", "Por cada 1 porción"],
            "rows": [
                {"nutrient": "Energía (kCal)", "values": ["59", "118"]},
                {"nutrient": "Proteínas (g)", "values": ["3,10", "6,20"]},
            ],
            "serving_size_text": "1 vaso (200 ml)",
            "servings_per_container": 5,
        }
    )
    assert parsed is not None
    assert parsed["base_unit"] == "ml"
    assert parsed["serving_size_value"] == 200.0
    assert parsed["serving_size_unit"] == "ml"

    tot_ok, clp_ok = compute_protein_economics(
        parsed["protein_g_per_100"],
        1000.0,
        1190,
        base_unit=parsed["base_unit"],
        net_content_unit="ml",
        serving_size_unit=parsed["serving_size_unit"],
    )
    assert tot_ok == 31.0
    assert clp_ok == round(1190 / 31.0, 2)

    # Incompatible units (ml base_unit vs g package) -> must return (None, None)
    tot_bad, clp_bad = compute_protein_economics(
        parsed["protein_g_per_100"],
        1000.0,
        1190,
        base_unit=parsed["base_unit"],
        net_content_unit="g",
        serving_size_unit=parsed["serving_size_unit"],
    )
    assert (tot_bad, clp_bad) == (None, None)

    # Dual header WITHOUT serving_size_unit -> base_unit must remain None
    ambiguous = parse_nutrition_from_structured(
        {
            "headers": ["Valores medios", "Por cada 100g/ml", "Por cada 1 porción"],
            "rows": [{"nutrient": "Proteínas (g)", "values": ["3,10", "6,20"]}],
        }
    )
    assert ambiguous is not None
    assert ambiguous["base_unit"] is None
