"""Unit tests for Jumbo.cl parsers (search, pagination, PDP, nutrition, gallery scoping)."""

from __future__ import annotations

from scrapling import Selector

from jumbo_parsers import (
    detect_jumbo_block,
    extract_jumbo_product_details,
    extract_jumbo_search_pagination,
    extract_jumbo_search_products,
    is_jumbo_hydrated,
)
from parsers import ProductRecord
from worker.nutrition_parser import parse_nutrition_from_structured


def test_jumbo_search_extraction_and_pagination() -> None:
    html = """
    <html>
      <head>
        <title>Leche colun | Jumbo.cl</title>
        <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "numberOfItems": 1,
            "itemListElement": [
              {
                "@type": "ListItem",
                "position": 1,
                "item": {
                  "@type": "Product",
                  "name": "Leche Colun Entera 1 L",
                  "url": "https://www.jumbo.cl/leche-entera-colun-caja-1-l-natural/p",
                  "image": "https://jumbocl.vteximg.com.br/arquivos/ids/348513-250-250/Leche.jpg",
                  "brand": {"@type": "Brand", "name": "Colun"},
                  "offers": {
                    "@type": "Offer",
                    "price": 1190,
                    "availability": "https://schema.org/InStock"
                  }
                }
              }
            ]
          }
        </script>
      </head>
      <body>
        <div data-cnstrc-num-results="72">
          <div data-cnstrc-item-id="6697" data-cnstrc-item-name="Leche Colun Entera 1 L" data-cnstrc-item-price="1190">
            <a href="/leche-entera-colun-caja-1-l-natural/p">Leche Colun Entera 1 L</a>
            <span>Oferta $1.190 $1.390 $1.190 x lt</span>
          </div>
        </div>
        <a href="/busqueda?ft=leche+colun&page=2">2</a>
      </body>
    </html>
    """
    page = Selector(html)
    page.fetched_at = "2026-11-19T23:00:00+00:00"  # type: ignore[attr-defined]
    assert detect_jumbo_block(page) is None
    assert is_jumbo_hydrated(page) is True

    items = extract_jumbo_search_products(page)
    assert len(items) == 1
    p = items[0]
    assert p.sku == "6697"
    assert p.name == "Leche Colun Entera 1 L"
    assert p.brand == "Colun"
    assert p.price_current == 1190
    assert p.price_normal == 1390
    assert p.unit_price == "$1.190 x lt"
    assert p.in_stock is True
    assert p.price_observed_at == "2026-11-19T23:00:00+00:00"
    assert p.stock_observed_at == "2026-11-19T23:00:00+00:00"

    pag = extract_jumbo_search_pagination(page)
    assert pag["max_page"] == 2


def test_jumbo_pdp_standalone_and_optional_fields() -> None:
    # Identifiable PDP (sku + name) WITHOUT gtin, price_normal, or availability
    html = """
    <html>
      <head>
        <title>Producto Sin GTIN | Jumbo.cl</title>
        <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Queso Artesanal 250 g",
            "sku": "9911",
            "brand": {"@type": "Brand", "name": "Artisan"},
            "image": ["https://jumbocl.vtexassets.com/arquivos/ids/111111-900-900/q.jpg"],
            "offers": {"@type": "Offer", "price": 3490}
          }
        </script>
      </head>
      <body>
        <main>
          <img src="https://jumbocl.vtexassets.com/arquivos/ids/111111-900-900/q.jpg" />
          <img src="https://jumbocl.vtexassets.com/arquivos/ids/999999-900-900/recommended.jpg" />
          <details>
            <summary>Ingredientes</summary>
            <div>Leche pasteurizada, sal, cuajo.</div>
          </details>
          <details>
            <summary>Información nutricional</summary>
            <div>Porción: 1 trozo (30 g) | Porciones por envase: 8</div>
            <table>
              <thead><tr><th>Valores medios</th><th>Por cada 100g/ml</th><th>Por cada 1 porción</th></tr></thead>
              <tbody>
                <tr><td>Proteínas (g)</td><td>25,0</td><td>7,5</td></tr>
              </tbody>
            </table>
          </details>
        </main>
      </body>
    </html>
    """
    page = Selector(html)
    page.fetched_at = "2026-11-19T23:05:00+00:00"  # type: ignore[attr-defined]
    rec = extract_jumbo_product_details(page)
    assert rec.details_status == "ok"
    assert rec.sku == "9911"
    assert rec.ean is None
    assert rec.in_stock is None
    assert rec.stock_observed_at is None
    assert rec.price_current == 3490
    assert rec.images == ["https://jumbocl.vtexassets.com/arquivos/ids/111111-900-900/q.jpg"]
    assert rec.ingredients == "Leche pasteurizada, sal, cuajo."

    parsed_nf = parse_nutrition_from_structured(rec.nutrition_facts)
    assert parsed_nf is not None
    assert parsed_nf["base_unit"] == "g"
    assert parsed_nf["protein_g_per_100"] == 25.0


def test_jumbo_pdp_sku_mismatch_aborts() -> None:
    html = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Product", "sku": "8888", "name": "Otro Producto"}
      </script>
    </head><body></body></html>
    """
    rec = extract_jumbo_product_details(Selector(html), record=ProductRecord(sku="6697", name="Leche"))
    assert rec.details_status == "sku_mismatch"


def test_jumbo_pdp_nutrition_pipe_separator_no_duplicate_headers_and_td_thead() -> None:
    # 1. Real Jumbo layout: pipe separator after Porcion:, thead > tr > th
    html_std = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Product", "sku": "1234", "name": "Leche Semidescremada 1 L"}
      </script>
    </head><body>
      <details>
        <summary>Información nutricional</summary>
        <div><span>Porción:</span><span>1 vaso (200 ml)</span></div>
        <div><span>Porciones por envase:</span><span>5</span></div>
        <table>
          <thead>
            <tr>
              <th>Valores medios</th>
              <th>Por cada 100g/ml</th>
              <th>Por cada 1 porción</th>
            </tr>
          </thead>
          <tbody>
            <tr><td>Energía (kCal)</td><td>45</td><td>90</td></tr>
            <tr><td>Proteínas (g)</td><td>3,20</td><td>6,40</td></tr>
          </tbody>
        </table>
      </details>
    </body></html>
    """
    rec = extract_jumbo_product_details(Selector(html_std))
    assert rec.nutrition_facts["headers"] == ["Valores medios", "Por cada 100g/ml", "Por cada 1 porción"]
    assert rec.nutrition_facts["serving_size_text"] == "1 vaso (200 ml)"
    assert rec.nutrition_facts["servings_per_container"] == "5"

    parsed = parse_nutrition_from_structured(rec.nutrition_facts)
    assert parsed is not None
    assert parsed["serving_size_value"] == 200.0
    assert parsed["serving_size_unit"] == "ml"
    assert parsed["energy_kcal_per_100"] == 45.0
    assert parsed["energy_kcal_per_serving"] == 90.0
    assert parsed["protein_g_per_100"] == 3.2
    assert parsed["protein_g_per_serving"] == 6.4

    # 2. Layout using <td> inside <thead> instead of <th>, and only serving measure in header
    html_td_header = """
    <html><head>
      <script type="application/ld+json">
        {"@type": "Product", "sku": "5678", "name": "Yogurt Proteina 140 g"}
      </script>
    </head><body>
      <details>
        <summary>Información nutricional</summary>
        <table>
          <thead>
            <tr>
              <td>Valores medios</td>
              <td>140 g</td>
            </tr>
          </thead>
          <tbody>
            <tr><td>Energía (kCal)</td><td>91</td></tr>
            <tr><td>Proteínas (g)</td><td>12,32</td></tr>
          </tbody>
        </table>
      </details>
    </body></html>
    """
    rec2 = extract_jumbo_product_details(Selector(html_td_header))
    assert rec2.nutrition_facts["headers"] == ["Valores medios", "140 g"]
    parsed2 = parse_nutrition_from_structured(rec2.nutrition_facts)
    assert parsed2 is not None
    assert parsed2["serving_size_value"] == 140.0
    assert parsed2["serving_size_unit"] == "g"
    assert parsed2["protein_g_per_serving"] == 12.32
    assert parsed2["protein_g_per_100"] == 8.8
    assert parsed2["energy_kcal_per_serving"] == 91.0
    assert parsed2["energy_kcal_per_100"] == 65.0


def test_jumbo_pdp_extracts_dl_specifications_dietary_conditions_and_description():
    html = """
    <html>
      <head>
        <script type="application/ld+json">
          {
            "@type": "Product",
            "sku": "144515",
            "name": "Pack 12 un. Leche Loncoleche Descremada 1 L",
            "additionalProperty": [
              {"@type": "PropertyValue", "name": "alimentaryConditions", "value": "Libre de Soya"},
              {"@type": "PropertyValue", "name": "alimentaryConditions", "value": "Libre de Gluten"},
              {"@type": "PropertyValue", "name": "Contenido Neto", "value": "12 lt"}
            ]
          }
        </script>
      </head>
      <body>
        <details open="">
          <summary><span>Descripción</span></summary>
          <div>Disfruta de una opción saludable con la leche descremada Loncoleche de 1 L.</div>
        </details>
        <details open="">
          <summary><span>Características</span></summary>
          <dl>
            <div><dt>Tipo de Producto</dt><dd>Leche Descremada</dd></div>
            <div><dt>Tipo de Leche</dt><dd>Leche de Vaca</dd></div>
            <div><dt>Envase</dt><dd>Tetrapack</dd></div>
          </dl>
        </details>
        <details open="">
          <summary><span>Condición alimentaria</span></summary>
          <ul>
            <li><span>Libre de <br><strong>Soya</strong></span></li>
            <li><span>Libre de <br><strong>Huevo</strong></span></li>
            <li><span>Libre de <br><strong>Gluten</strong></span></li>
          </ul>
        </details>
      </body>
    </html>
    """
    rec = extract_jumbo_product_details(Selector(html))
    assert rec.details_status == "ok"
    assert rec.description == "Disfruta de una opción saludable con la leche descremada Loncoleche de 1 L."
    assert rec.specifications["Tipo de Producto"] == "Leche Descremada"
    assert rec.specifications["Tipo de Leche"] == "Leche de Vaca"
    assert rec.specifications["Envase"] == "Tetrapack"
    assert rec.specifications["Contenido Neto"] == "12 lt"
    assert rec.specifications["Condición alimentaria"] == [
        "Libre de Soya",
        "Libre de Gluten",
        "Libre de Huevo",
    ]

