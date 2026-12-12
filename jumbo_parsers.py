"""HTML and JSON-LD parsers for Jumbo.cl search and product detail pages."""

from __future__ import annotations

import math
import re
from typing import Any
from urllib.parse import urljoin

from scrapling import Selector

from parsers import (
    ProductRecord,
    extract_json_ld,
    normalize_gtin,
    parse_clp_price,
    parse_schema_availability,
)

JUMBO_BLOCK_TITLE_MARKERS = (
    "attention required",
    "just a moment",
    "access denied",
    "verify you are human",
)

JUMBO_BLOCK_HTML_MARKERS = (
    "cf-turnstile",
    "g-recaptcha",
    "h-captcha",
    "verify you are human",
)

_UNIT_PRICE_RE = re.compile(r"\$\s*[\d.]+\s*x\s*(?:lt|l|ml|kg|g|gr|un)\b", re.IGNORECASE)
_PRICE_RE = re.compile(r"\$\s*[\d.]+")
_PORCION_RE = re.compile(r"Porci[oó]n\s*:\s*(?:\|\s*)?([^|\n]+)", re.IGNORECASE)
_PORCIONES_ENVASE_RE = re.compile(r"Porciones\s+por\s+envase\s*:\s*(?:\|\s*)?(\d+(?:[.,]\d+)?)", re.IGNORECASE)


def detect_jumbo_block(page: Selector) -> str | None:
    """Return a block reason if the Jumbo response is an anti-bot/WAF challenge, else None."""
    status = getattr(page, "status", None)
    if status == 403:
        return "HTTP 403 Forbidden en Jumbo.cl"

    title = (page.css("title::text").get() or "").strip()
    title_lower = title.lower()
    for marker in JUMBO_BLOCK_TITLE_MARKERS:
        if marker in title_lower:
            return f"Desafío anti-bot detectado en el título de Jumbo: {title!r}"

    html_sample = (getattr(page, "html_content", None) or str(page))[:15000].lower()
    for marker in JUMBO_BLOCK_HTML_MARKERS:
        if marker in html_sample:
            return f"Marcador de desafío/CAPTCHA detectado en Jumbo ({marker})"

    return None


def is_jumbo_hydrated(page: Selector) -> bool:
    """Return True if Jumbo response contains hydrated search cards, JSON-LD Product/ItemList, or nutrition table."""
    if page.css("[data-cnstrc-item-id]"):
        return True
    for ld in extract_json_ld(page):
        if ld.get("@type") in ("Product", "ItemList"):
            return True
    if page.css("details table"):
        return True
    return False


def extract_jumbo_search_products(
    page: Selector,
    base_url: str = "https://www.jumbo.cl",
    limit: int | None = None,
    adaptive: bool = True,
) -> list[ProductRecord]:
    """Extract products from a Jumbo.cl search/category response."""
    fetched_at = getattr(page, "fetched_at", None)

    ld_by_url: dict[str, dict[str, Any]] = {}
    for ld in extract_json_ld(page):
        if ld.get("@type") == "ItemList":
            for entry in ld.get("itemListElement") or []:
                item = entry.get("item") if isinstance(entry, dict) else None
                if isinstance(item, dict) and item.get("url"):
                    ld_by_url[str(item["url"])] = item

    records: list[ProductRecord] = []
    for card in page.css("[data-cnstrc-item-id]"):
        sku = (card.attrib.get("data-cnstrc-item-id") or "").strip() or None
        name = (card.attrib.get("data-cnstrc-item-name") or "").strip() or None
        raw_price = card.attrib.get("data-cnstrc-item-price")
        price_current = parse_clp_price(raw_price)

        href = None
        for a in card.css("a"):
            cand = a.attrib.get("href")
            if cand and "/p" in cand:
                href = urljoin(base_url, cand)
                break

        ld_item = ld_by_url.get(href or "") or {}
        if not name:
            name = ld_item.get("name")
        brand_obj = ld_item.get("brand")
        brand = brand_obj.get("name") if isinstance(brand_obj, dict) else brand_obj

        offers = ld_item.get("offers") if isinstance(ld_item.get("offers"), dict) else {}
        if price_current is None:
            price_current = parse_clp_price(offers.get("price"))
        in_stock = parse_schema_availability(offers.get("availability"))

        card_text = card.get_all_text(separator=" | ", strip=True)
        prices_found = [parse_clp_price(m.group(0)) for m in _PRICE_RE.finditer(card_text)]
        prices_valid = [p for p in prices_found if p is not None and p > 0]
        price_normal = max(prices_valid) if prices_valid else price_current
        if price_current is not None and price_normal is not None and price_normal < price_current:
            price_normal = price_current

        unit_m = _UNIT_PRICE_RE.search(card_text)
        unit_price = unit_m.group(0).strip() if unit_m else None

        image_url = ld_item.get("image")
        if isinstance(image_url, list):
            image_url = image_url[0] if image_url else None

        records.append(
            ProductRecord(
                sku=sku,
                name=name,
                brand=str(brand).strip() if brand else None,
                price_current=price_current,
                price_normal=price_normal,
                unit_price=unit_price,
                in_stock=in_stock,
                price_observed_at=fetched_at if price_current is not None else None,
                stock_observed_at=fetched_at if in_stock is not None else None,
                url=href,
                image_url=image_url,
            )
        )
        if limit is not None and len(records) >= limit:
            break

    return records


def extract_jumbo_search_pagination(page: Selector) -> dict[str, int]:
    """Extract current_page and max_page from Jumbo.cl search results."""
    max_page = 1
    num_el = page.css("[data-cnstrc-num-results]")
    if num_el:
        raw_total = num_el[0].attrib.get("data-cnstrc-num-results")
        if raw_total and raw_total.isdigit():
            total = int(raw_total)
            if total > 0:
                max_page = max(1, math.ceil(total / 40))

    for a in page.css('a[href*="page="]'):
        href = a.attrib.get("href") or ""
        m = re.search(r"[?&]page=(\d+)", href)
        if m:
            max_page = max(max_page, int(m.group(1)))

    return {"current_page": 1, "max_page": max_page}


def _extract_jumbo_pdp_gallery(page: Selector, ld_images: list[str]) -> list[str]:
    """Extract gallery images scoped strictly to the main PDP gallery, avoiding recommended carousels."""
    # Scope to main product container or known VTEX asset IDs from JSON-LD
    gallery: list[str] = []
    seen: set[str] = set()

    # First check images inside the first <main> section (before recommendation carousels)
    main_imgs = page.css("main img")
    known_ids = {
        m.group(1)
        for url in ld_images
        for m in [re.search(r"/arquivos/ids/(\d+)", str(url))]
        if m
    }

    for img in main_imgs:
        src = (img.attrib.get("src") or "").strip()
        if not src or "vtex" not in src:
            continue
        # Skip thumbnails (80x80) and recommended carousel items if we know primary asset IDs
        if "-80-80" in src or "width=80" in src:
            continue
        m_id = re.search(r"/arquivos/ids/(\d+)", src)
        if known_ids and m_id and m_id.group(1) not in known_ids:
            continue
        if src not in seen:
            seen.add(src)
            gallery.append(src)

    for url in ld_images:
        u = str(url).strip()
        if u and u not in seen:
            seen.add(u)
            gallery.append(u)

    return gallery


def extract_jumbo_product_details(page: Selector, record: ProductRecord | None = None) -> ProductRecord:
    """Extract Jumbo.cl PDP details (SKU, GTIN/EAN, price, availability, gallery, ingredients, nutrition)."""
    fetched_at = getattr(page, "fetched_at", None)
    product = record or ProductRecord()

    ld_product: dict[str, Any] = {}
    for ld in extract_json_ld(page):
        if ld.get("@type") == "Product":
            ld_product = ld
            break

    pdp_sku = str(ld_product.get("sku")).strip() if ld_product.get("sku") is not None else None
    if pdp_sku and product.sku and pdp_sku != product.sku:
        product.details_status = "sku_mismatch"
        return product

    if pdp_sku:
        product.sku = pdp_sku
    if not product.sku:
        product.details_status = "missing_sku"
        return product

    pdp_name = ld_product.get("name") or (page.css("h1::text").get() or "").strip() or None
    if pdp_name:
        product.name = pdp_name

    brand_obj = ld_product.get("brand")
    pdp_brand = brand_obj.get("name") if isinstance(brand_obj, dict) else brand_obj
    if pdp_brand:
        product.brand = str(pdp_brand).strip()

    if ld_product.get("description"):
        product.description = str(ld_product["description"]).strip()

    gtin_ean = normalize_gtin(ld_product.get("gtin") or ld_product.get("gtin13"))
    if gtin_ean is not None:
        product.ean = gtin_ean

    offers = ld_product.get("offers") if isinstance(ld_product.get("offers"), dict) else {}
    pdp_price = parse_clp_price(offers.get("price"))
    if pdp_price is not None and pdp_price > 0:
        product.price_current = pdp_price
        product.price_observed_at = fetched_at

    pdp_avail = parse_schema_availability(offers.get("availability"))
    if pdp_avail is not None:
        product.in_stock = pdp_avail
        product.stock_observed_at = fetched_at

    ld_imgs_raw = ld_product.get("image")
    ld_images = (
        [str(x) for x in ld_imgs_raw if x]
        if isinstance(ld_imgs_raw, list)
        else ([str(ld_imgs_raw)] if ld_imgs_raw else [])
    )
    gallery = _extract_jumbo_pdp_gallery(page, ld_images)
    if gallery:
        product.images = gallery
        if not product.image_url:
            product.image_url = gallery[0]

    dietary_conditions: list[str] = []
    additional_props = ld_product.get("additionalProperty")
    if isinstance(additional_props, list):
        for prop in additional_props:
            if not isinstance(prop, dict):
                continue
            pname = str(prop.get("name") or "").strip()
            pval = prop.get("value")
            if not pname or pval is None:
                continue
            pval_str = str(pval).strip()
            if not pval_str:
                continue
            if pname.lower() == "alimentaryconditions":
                if pval_str not in dietary_conditions:
                    dietary_conditions.append(pval_str)
            elif pname not in product.specifications:
                product.specifications[pname] = pval_str

    for det in page.css("details"):
        txt = det.get_all_text(separator=" | ", strip=True)
        low = txt.lower()
        if (low.startswith("descripción") or low.startswith("descripcion")) and not product.description:
            cleaned = re.sub(
                r"^Descripci[oó]n\s*\|\s*(?:Descripci[oó]n\s*\|\s*)?",
                "",
                txt,
                flags=re.IGNORECASE,
            ).strip()
            if cleaned:
                product.description = cleaned
        elif low.startswith("ingredientes") or "ingredientes |" in low:
            cleaned = re.sub(r"^Ingredientes\s*\|\s*(?:Ingredientes\s*\|\s*)?", "", txt, flags=re.IGNORECASE).strip()
            if cleaned:
                product.ingredients = cleaned
        elif low.startswith("condición alimentaria") or low.startswith("condicion alimentaria") or "condición alimentaria |" in low or "condicion alimentaria |" in low:
            li_items = [
                re.sub(r"\s+", " ", li.get_all_text(separator=" ", strip=True)).strip()
                for li in det.css("li")
            ]
            li_items = [item for item in li_items if item]
            if li_items:
                for item in li_items:
                    if item not in dietary_conditions:
                        dietary_conditions.append(item)
            else:
                cleaned = re.sub(
                    r"^Condici[oó]n\s+alimentaria\s*\|\s*(?:Condici[oó]n\s+alimentaria\s*\|\s*)?",
                    "",
                    txt,
                    flags=re.IGNORECASE,
                ).strip()
                if cleaned and cleaned not in dietary_conditions:
                    dietary_conditions.append(cleaned)
        elif low.startswith("características") or low.startswith("caracteristicas") or "características |" in low or "caracteristicas |" in low:
            parsed_specs: dict[str, str] = {}
            dts = det.css("dt")
            dds = det.css("dd")
            if dts and len(dts) == len(dds):
                for dt, dd in zip(dts, dds):
                    k = dt.get_all_text(separator=" ", strip=True).rstrip(":").strip()
                    v = dd.get_all_text(separator=" ", strip=True).strip()
                    if k and v:
                        parsed_specs[k] = v
            if not parsed_specs:
                tables = det.css("table")
                if tables:
                    for tr in tables[0].css("tr"):
                        cells = [c.get_all_text(strip=True) for c in tr.css("th, td")]
                        if len(cells) >= 2 and cells[0]:
                            parsed_specs[cells[0].rstrip(":")] = " | ".join(c for c in cells[1:] if c)
            if not parsed_specs:
                cleaned = re.sub(
                    r"^Caracter[ií]sticas\s*\|\s*(?:Caracter[ií]sticas\s*\|\s*)?",
                    "",
                    txt,
                    flags=re.IGNORECASE,
                ).strip()
                for part in [p.strip() for p in cleaned.split("|") if p.strip()]:
                    if ":" in part:
                        k, v = part.split(":", 1)
                        if k.strip() and v.strip():
                            parsed_specs[k.strip()] = v.strip()
                if not parsed_specs and cleaned:
                    parsed_specs["Características"] = cleaned
            if parsed_specs:
                product.specifications.update(parsed_specs)
        elif "información nutricional" in low or "valores medios" in low:
            tables = det.css("table")
            if tables:
                t = tables[0]
                header_nodes = (
                    t.css("thead tr:first-child th")
                    or t.css("thead tr:first-child td")
                    or t.css("tr:first-child th")
                )
                headers = [th.get_all_text(strip=True) for th in header_nodes]
                rows = []
                for tr in t.css("tbody tr"):
                    cells = [td.get_all_text(strip=True) for td in tr.css("td, th")]
                    if len(cells) >= 2:
                        rows.append({"nutrient": cells[0], "values": cells[1:] if len(cells) > 2 else cells[1]})
                if rows:
                    nf: dict[str, Any] = {"headers": headers, "rows": rows}
                    m_porc = _PORCION_RE.search(txt)
                    if m_porc:
                        nf["serving_size_text"] = m_porc.group(1).strip()
                    m_cnt = _PORCIONES_ENVASE_RE.search(txt)
                    if m_cnt:
                        nf["servings_per_container"] = m_cnt.group(1).replace(",", ".")
                    product.nutrition_facts = nf

    if dietary_conditions:
        product.specifications["Condición alimentaria"] = dietary_conditions

    product.details_status = "ok"
    return product
