"""Unit tests for Lider.cl Scrapling parsers."""

import json
import sys
from pathlib import Path

import pytest
from scrapling import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from parsers import (
    BlockDetectedError,
    extract_product_details,
    extract_search_products,
    parse_clp_price,
)


def test_parse_clp_price():
    assert parse_clp_price("$4.390") == 4390
    assert parse_clp_price("$3.650") == 3650
    assert parse_clp_price(1990) == 1990
    assert parse_clp_price("") is None


def test_detects_robot_or_human_block():
    html = "<html><head><title>Robot or human?</title></head><body>Please verify</body></html>"
    page = Selector(html, url="https://www.lider.cl/blocked?url=abc")
    with pytest.raises(BlockDetectedError):
        extract_search_products(page)


def test_extract_search_products_next_data_with_limit():
    next_payload = {
        "props": {
            "pageProps": {
                "initialData": {
                    "searchResult": {
                        "itemStacks": [
                            {
                                "items": [
                                    {
                                        "id": "001",
                                        "usItemId": "001",
                                        "name": "Leche Entera 1L",
                                        "brand": "Colun",
                                        "price": 1150,
                                        "priceInfo": {
                                            "linePrice": "$1.150",
                                            "wasPrice": "$1.390",
                                            "savings": "Ahorra $240",
                                            "savingsAmt": 240,
                                            "unitPrice": "$1.150/Litro",
                                        },
                                        "canonicalUrl": "/ip/leche-entera/001",
                                        "availabilityStatusV2": {"display": "Disponible", "value": "IN_STOCK"},
                                        "isOutOfStock": False,
                                    },
                                    {
                                        "id": "002",
                                        "name": "Yogurt Natural",
                                        "price": 990,
                                    },
                                ]
                            }
                        ]
                    }
                }
            }
        }
    }
    html = f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(next_payload)}</script></body></html>'
    page = Selector(html, url="https://www.lider.cl/search?q=lacteos")

    items = extract_search_products(page, limit=1)
    assert len(items) == 1
    p = items[0]
    assert p.sku == "001"
    assert p.name == "Leche Entera 1L"
    assert p.brand == "Colun"
    assert p.price_current == 1150
    assert p.price_normal == 1390
    assert p.savings_amount == 240
    assert p.unit_price == "$1.150/Litro"
    assert p.in_stock is True
    assert p.url == "https://www.lider.cl/ip/leche-entera/001"


def test_extract_product_details_with_nutrition_table_html():
    html = """
    <html>
      <head><title>Leche Entera 1L</title></head>
      <body>
        <section>
          <h2>Información nutricional</h2>
          <table>
            <thead><tr><th>Nutriente</th><th>Por 100 ml</th><th>Por porción</th></tr></thead>
            <tbody>
              <tr><td>Energía (kcal)</td><td>61</td><td>122</td></tr>
              <tr><td>Proteínas (g)</td><td>3.1</td><td>6.2</td></tr>
            </tbody>
          </table>
        </section>
      </body>
    </html>
    """
    page = Selector(html, url="https://www.lider.cl/ip/leche-entera/001")
    enriched = extract_product_details(page)
    assert enriched.details_status == "ok"
    assert enriched.nutrition_facts["headers"] == ["Nutriente", "Por 100 ml", "Por porción"]
    assert len(enriched.nutrition_facts["rows"]) == 2
    assert enriched.nutrition_facts["rows"][0]["Nutriente"] == "Energía (kcal)"
