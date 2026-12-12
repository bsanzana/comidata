"""Parsers and data models for extracting Lider.cl product and nutrition data with Scrapling."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable
from urllib.parse import urljoin

from scrapling import Selector


class BlockDetectedError(RuntimeError):
    """Raised when the target site returns an anti-bot or CAPTCHA challenge page."""


@dataclass
class ProductRecord:
    """Normalized representation of a Lider.cl product."""

    sku: str | None = None
    ean: str | None = None
    us_item_id: str | None = None
    offer_id: str | None = None
    name: str | None = None
    brand: str | None = None
    category_path: list[str] = field(default_factory=list)
    department: str | None = None
    catalog_product_type: str | None = None
    price_current: int | float | None = None
    price_normal: int | float | None = None
    price_display: str | None = None
    was_price_display: str | None = None
    savings_text: str | None = None
    savings_amount: int | float | None = None
    unit_price: str | None = None
    currency: str = "CLP"
    availability_status: str | None = None
    availability_display: str | None = None
    in_stock: bool | None = None
    can_add_to_cart: bool | None = None
    seller_name: str | None = None
    seller_type: str | None = None
    badges: list[str] = field(default_factory=list)
    fulfillment: list[dict[str, Any]] = field(default_factory=list)
    rating: float | None = None
    reviews_count: int | None = None
    url: str | None = None
    image_url: str | None = None
    images: list[str] = field(default_factory=list)
    description: str | None = None
    ingredients: str | None = None
    nutrition_facts: dict[str, Any] = field(default_factory=dict)
    specifications: dict[str, Any] = field(default_factory=dict)
    details_status: str = "not_requested"
    price_observed_at: str | None = None
    stock_observed_at: str | None = None
    raw_listing_extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize product record to a JSON-compatible dictionary."""
        return asdict(self)


BLOCK_TITLE_MARKERS = (
    "robot or human",
    "verify you are human",
    "access denied",
    "attention required",
    "just a moment",
)

BLOCK_HTML_MARKERS = (
    "px-captcha",
    "_pxhd",
    "cf-turnstile",
    "g-recaptcha",
    "h-captcha",
    "verify you are human",
    "are you a robot",
    "geo.captcha-delivery.com",
    "datadome",
)


def detect_block(page: Selector) -> str | None:
    """Return a block reason string if the response is an anti-bot/CAPTCHA gate, else None."""
    page_url = str(getattr(page, "url", "") or "").lower()
    if "/blocked" in page_url:
        return f"Redirigido a página de verificación anti-bot ({getattr(page, 'url', '')})"

    title = (page.css("title::text").get() or "").strip()
    title_lower = title.lower()
    for marker in BLOCK_TITLE_MARKERS:
        if marker in title_lower:
            return f"Desafío anti-bot detectado en el título: {title!r}"

    html_sample = (getattr(page, "html_content", None) or str(page))[:15000].lower()
    for marker in BLOCK_HTML_MARKERS:
        if marker in html_sample:
            return f"Marcador de desafío/CAPTCHA detectado ({marker})"

    return None


def ensure_not_blocked(page: Selector) -> None:
    """Raise BlockDetectedError if the page contains an anti-bot or CAPTCHA challenge."""
    reason = detect_block(page)
    if reason:
        raise BlockDetectedError(reason)


def parse_clp_price(value: Any) -> int | float | None:
    """Parse a Chilean Peso string like '$4.390' or numeric value into a number."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    if not text:
        return None
    cleaned = re.sub(r"[^\d,]", "", text)
    if not cleaned:
        return None
    if "," in cleaned:
        try:
            return float(cleaned.replace(",", "."))
        except ValueError:
            return None
    try:
        return int(cleaned)
    except ValueError:
        return None


def parse_next_data(page: Selector) -> dict[str, Any] | None:
    """Extract and decode Next.js __NEXT_DATA__ JSON payload if present."""
    raw = page.css("#__NEXT_DATA__::text").get()
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def extract_json_ld(page: Selector) -> list[dict[str, Any]]:
    """Extract all valid JSON-LD objects from the page."""
    results: list[dict[str, Any]] = []
    for raw in page.css('script[type="application/ld+json"]::text').getall():
        if not raw or not raw.strip():
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            results.append(parsed)
        elif isinstance(parsed, list):
            results.extend(item for item in parsed if isinstance(item, dict))
    return results


def _extract_badges(item: dict[str, Any]) -> list[str]:
    badges: list[str] = []
    badge_data = item.get("badges") or {}
    for flag in badge_data.get("flags") or []:
        if isinstance(flag, dict) and flag.get("text"):
            badges.append(str(flag["text"]).strip())
    for group in badge_data.get("groups") or []:
        if not isinstance(group, dict):
            continue
        for member in group.get("members") or []:
            if isinstance(member, dict) and member.get("text"):
                label = f"{member['text']}{member.get('slaText') or ''}".strip()
                if label:
                    badges.append(label)
    if item.get("flag") and str(item["flag"]).strip() not in badges:
        badges.append(str(item["flag"]).strip())
    return list(dict.fromkeys(badges))


def _item_to_record(item: dict[str, Any], base_url: str, fetched_at: str | None = None) -> ProductRecord:
    price_info = item.get("priceInfo") or {}
    category_info = item.get("category") or {}
    category_path = [
        str(node["name"]).strip()
        for node in (category_info.get("path") or [])
        if isinstance(node, dict) and node.get("name")
    ]
    availability = item.get("availabilityStatusV2") or {}
    image_info = item.get("imageInfo") or {}
    rating_info = item.get("rating") or {}

    canonical = item.get("canonicalUrl")
    full_url = urljoin(base_url, canonical) if canonical else None

    price_current = item.get("price")
    if price_current is None:
        price_current = parse_clp_price(price_info.get("linePrice"))

    price_normal = parse_clp_price(
        price_info.get("wasPrice") or price_info.get("itemPrice")
    )
    if price_normal is None:
        price_normal = price_current

    rating_val = item.get("averageRating")
    if rating_val is None:
        rating_val = rating_info.get("averageRating")
    reviews_val = item.get("numberOfReviews")
    if reviews_val is None:
        reviews_val = rating_info.get("numberOfReviews")

    sku_val = item.get("id") or item.get("usItemId")
    price_cur = price_current
    in_stock_val = (not item.get("isOutOfStock")) if item.get("isOutOfStock") is not None else None
    return ProductRecord(
        sku=sku_val,
        ean=normalize_walmart_sku_to_ean(sku_val),
        us_item_id=item.get("usItemId"),
        offer_id=item.get("offerId"),
        name=item.get("name"),
        brand=item.get("brand"),
        category_path=category_path,
        department=item.get("departmentName"),
        catalog_product_type=item.get("catalogProductType"),
        price_current=price_current,
        price_normal=price_normal,
        price_display=price_info.get("linePriceDisplay") or price_info.get("linePrice"),
        was_price_display=price_info.get("wasPrice") or None,
        savings_text=price_info.get("savings") or None,
        savings_amount=price_info.get("savingsAmt"),
        unit_price=price_info.get("unitPrice") or None,
        availability_status=availability.get("value"),
        availability_display=availability.get("display") or item.get("availabilityStatusDisplayValue"),
        in_stock=in_stock_val,
        price_observed_at=fetched_at if price_cur is not None else None,
        stock_observed_at=fetched_at if in_stock_val is not None else None,
        can_add_to_cart=item.get("canAddToCart"),
        seller_name=item.get("sellerName"),
        seller_type=item.get("sellerType"),
        badges=_extract_badges(item),
        fulfillment=item.get("fulfillmentSummary") or [],
        rating=float(rating_val) if rating_val is not None else None,
        reviews_count=int(reviews_val) if reviews_val is not None else None,
        url=full_url,
        image_url=image_info.get("thumbnailUrl") or item.get("image"),
        description=(item.get("shortDescription") or item.get("description") or None),
        raw_listing_extra={
            k: item.get(k)
            for k in ("salesUnit", "salesUnitType", "weightIncrement", "averageWeight", "productAttributes")
            if item.get(k) not in (None, {}, [])
        },
    )


def _iter_next_search_items(next_data: dict[str, Any]) -> Iterable[dict[str, Any]]:
    page_props = next_data.get("props", {}).get("pageProps", {})
    initial_data = page_props.get("initialData") or {}
    search_result = initial_data.get("searchResult") or {}
    for stack in search_result.get("itemStacks") or []:
        if not isinstance(stack, dict):
            continue
        for item in stack.get("items") or []:
            if isinstance(item, dict) and item.get("name"):
                yield item


def extract_dom_products(
    page: Selector,
    base_url: str = "https://www.lider.cl",
    adaptive: bool = False,
) -> list[ProductRecord]:
    """Fallback DOM extractor using Scrapling CSS selectors and JSON-LD."""
    products: list[ProductRecord] = []

    for ld in extract_json_ld(page):
        if ld.get("@type") == "ItemList":
            for entry in ld.get("itemListElement") or []:
                item = entry.get("item") if isinstance(entry, dict) else None
                if not isinstance(item, dict):
                    continue
                offers = item.get("offers") if isinstance(item.get("offers"), dict) else {}
                fetched_at = getattr(page, "fetched_at", None)
                price_cur = parse_clp_price(offers.get("price"))
                in_stock_val = parse_schema_availability(offers.get("availability"))
                sku_val = item.get("sku")
                products.append(
                    ProductRecord(
                        sku=sku_val,
                        ean=normalize_walmart_sku_to_ean(sku_val),
                        name=item.get("name"),
                        brand=(item.get("brand") or {}).get("name")
                        if isinstance(item.get("brand"), dict)
                        else item.get("brand"),
                        price_current=price_cur,
                        price_display=str(offers.get("price")) if offers.get("price") else None,
                        currency=offers.get("priceCurrency") or "CLP",
                        in_stock=in_stock_val,
                        price_observed_at=fetched_at if price_cur is not None else None,
                        stock_observed_at=fetched_at if in_stock_val is not None else None,
                        url=urljoin(base_url, item["url"]) if item.get("url") else None,
                        image_url=item.get("image"),
                        description=item.get("description"),
                    )
                )
    if products:
        return products

    card_selectors = [
        '[data-testid="list-view"] > div',
        '[data-item-id]',
        'a[href*="/ip/"]',
    ]
    for selector in card_selectors:
        cards = page.css(selector, adaptive=adaptive)
        if not cards:
            continue
        for card in cards:
            href = card.attrib.get("href") or card.css('a[href*="/ip/"]::attr(href)').get()
            name = (
                card.css('[data-automation-id="product-title"]::text').get()
                or card.css("span[data-automation-id]::text").get()
                or card.get_all_text(strip=True)
            )
            if not name and not href:
                continue
            price_text = card.css('[data-automation-id="product-price"]::text').get()
            products.append(
                ProductRecord(
                    sku=card.attrib.get("data-item-id"),
                    name=name.strip() if name else None,
                    price_current=parse_clp_price(price_text),
                    price_display=price_text.strip() if price_text else None,
                    url=urljoin(base_url, href) if href else None,
                )
            )
        if products:
            break
    return products


def extract_search_products(
    page: Selector,
    base_url: str = "https://www.lider.cl",
    limit: int | None = None,
    adaptive: bool = False,
) -> list[ProductRecord]:
    """Extract products from a Lider.cl search/category response."""
    ensure_not_blocked(page)

    records: list[ProductRecord] = []
    fetched_at = getattr(page, "fetched_at", None)
    next_data = parse_next_data(page)
    if next_data:
        for item in _iter_next_search_items(next_data):
            records.append(_item_to_record(item, base_url=base_url, fetched_at=fetched_at))
            if limit is not None and len(records) >= limit:
                return records

    if not records:
        records = extract_dom_products(page, base_url=base_url, adaptive=adaptive)
        if limit is not None:
            records = records[:limit]

    return records


def _find_first_nested(obj: Any, target_keys: set[str]) -> Any:
    """Recursively find the first non-empty value matching any key in target_keys."""
    if isinstance(obj, dict):
        for key, val in obj.items():
            if key in target_keys and val not in (None, "", [], {}):
                return val
        for val in obj.values():
            found = _find_first_nested(val, target_keys)
            if found not in (None, "", [], {}):
                return found
    elif isinstance(obj, list):
        for elem in obj:
            found = _find_first_nested(elem, target_keys)
            if found not in (None, "", [], {}):
                return found
    return None


def _extract_nutrition_table_from_dom(page: Selector) -> dict[str, Any]:
    """Extract nutritional table key-value rows from HTML tables near nutrition headings."""
    nutrition: dict[str, Any] = {}
    tables = page.css("table")
    for table in tables:
        table_text = (table.get_all_text(strip=True) or "").lower()
        parent_text = (table.parent.get_all_text(strip=True) or "").lower() if table.parent else ""
        if not any(
            kw in table_text or kw in parent_text
            for kw in ("energía", "energia", "proteína", "proteina", "carbohidrato", "sodio", "grasa", "nutricional")
        ):
            continue

        headers = [h.get_all_text(strip=True) for h in table.css("thead th, thead td")]
        body_rows = table.css("tbody tr") or table.css("tr")
        if not headers and body_rows:
            first_tr = body_rows[0]
            first_cells = [c.get_all_text(strip=True) for c in first_tr.css("th, td")]
            first_cells = [c for c in first_cells if c]
            only_th = bool(first_tr.css("th")) and not bool(first_tr.css("td"))
            has_100_col = any("100" in c.lower() for c in first_cells[1:])
            first_norm = first_cells[0].lower() if first_cells else ""
            is_nutrient_row = any(
                first_norm.startswith(prefix)
                for prefix in ("energ", "prote", "grasa", "hidrat", "carbo", "azúcar", "azucar", "sodio")
            )
            if first_cells and (only_th or (has_100_col and not is_nutrient_row)):
                headers = first_cells
                body_rows = body_rows[1:]

        rows: list[dict[str, Any]] = []
        for tr in body_rows:
            cells = [c.get_all_text(strip=True) for c in tr.css("th, td")]
            cells = [c for c in cells if c]
            if len(cells) >= 2 and cells != headers:
                if headers and len(headers) == len(cells):
                    rows.append(dict(zip(headers, cells)))
                else:
                    rows.append({"nutrient": cells[0], "values": cells[1:] if len(cells) > 2 else cells[1]})
        if rows:
            nutrition["headers"] = headers
            nutrition["rows"] = rows
            break
    return nutrition


def extract_product_details(page: Selector, record: ProductRecord | None = None) -> ProductRecord:
    """Enrich a ProductRecord using a Lider.cl product detail page (/ip/...)."""
    ensure_not_blocked(page)
    product = record or ProductRecord()

    next_data = parse_next_data(page)
    if next_data:
        page_props = next_data.get("props", {}).get("pageProps", {})
        initial_data = page_props.get("initialData") or {}
        prod_obj = _find_first_nested(initial_data, {"product"}) or initial_data
        idml_obj = _find_first_nested(initial_data, {"idml"}) or {}

        if not product.name and isinstance(prod_obj, dict):
            product.name = prod_obj.get("name")
        if not product.brand and isinstance(prod_obj, dict):
            product.brand = prod_obj.get("brand")

        image_info = _find_first_nested(prod_obj, {"imageInfo"}) or _find_first_nested(initial_data, {"imageInfo"})
        if isinstance(image_info, dict):
            all_imgs = image_info.get("allImages") or []
            if isinstance(all_imgs, list):
                urls = [
                    img.get("url")
                    for img in all_imgs
                    if isinstance(img, dict) and isinstance(img.get("url"), str) and img.get("url")
                ]
                if urls:
                    product.images = list(dict.fromkeys(urls))
                    if not product.image_url:
                        product.image_url = product.images[0]

        if not product.description:
            desc = _find_first_nested(idml_obj, {"longDescription", "shortDescription"}) or _find_first_nested(
                prod_obj, {"shortDescription", "longDescription"}
            )
            if isinstance(desc, str):
                product.description = desc.strip()

        ingredients = _find_first_nested(idml_obj, {"ingredients"}) or _find_first_nested(
            initial_data, {"ingredients", "ingredientStatement"}
        )
        if isinstance(ingredients, str):
            product.ingredients = ingredients.strip()
        elif isinstance(ingredients, dict) and ingredients.get("value"):
            product.ingredients = str(ingredients["value"]).strip()

        nutrition_raw = _find_first_nested(
            idml_obj, {"nutritionFacts", "nutritionalInformation", "nutrients"}
        ) or _find_first_nested(initial_data, {"nutritionFacts", "nutritionalInformation"})
        if isinstance(nutrition_raw, dict):
            product.nutrition_facts = nutrition_raw
        elif isinstance(nutrition_raw, list):
            product.nutrition_facts = {"items": nutrition_raw}

        specs_raw = _find_first_nested(idml_obj, {"specifications", "productAttributes"})
        if isinstance(specs_raw, dict):
            product.specifications = specs_raw
        elif isinstance(specs_raw, list):
            product.specifications = {
                str(s["name"]): s.get("value")
                for s in specs_raw
                if isinstance(s, dict) and s.get("name")
            }

    if not product.nutrition_facts:
        dom_nutrition = _extract_nutrition_table_from_dom(page)
        if dom_nutrition:
            product.nutrition_facts = dom_nutrition

    fetched_at = getattr(page, "fetched_at", None)
    for ld in extract_json_ld(page):
        if ld.get("@type") == "Product":
            product.name = product.name or ld.get("name")
            product.sku = product.sku or ld.get("sku")
            product.description = product.description or ld.get("description")
            offers = ld.get("offers") if isinstance(ld.get("offers"), dict) else {}
            if product.in_stock is None:
                avail = parse_schema_availability(offers.get("availability"))
                if avail is not None:
                    product.in_stock = avail
                    product.stock_observed_at = fetched_at

    if product.ean is None and product.sku:
        product.ean = normalize_walmart_sku_to_ean(product.sku)

    product.details_status = "ok"
    return product


def extract_search_pagination(page: Selector) -> dict[str, int]:
    """Extract current_page and max_page from Lider.cl __NEXT_DATA__ search results."""
    next_data = parse_next_data(page)
    if not next_data:
        return {"current_page": 1, "max_page": 1}

    page_props = next_data.get("props", {}).get("pageProps", {})
    initial_data = page_props.get("initialData") or {}
    search_result = initial_data.get("searchResult") or {}
    pagination = search_result.get("paginationV2") or search_result.get("pagination") or {}

    max_page = pagination.get("maxPage") or pagination.get("totalPages") or 1
    current_page = pagination.get("currentPage") or pagination.get("page") or 1
    try:
        return {
            "current_page": max(1, int(current_page)),
            "max_page": max(1, int(max_page)),
        }
    except (TypeError, ValueError):
        return {"current_page": 1, "max_page": 1}


_MULTIPACK_RE = re.compile(
    r"(\d+)\s*(?:un(?:id(?:ades)?)?\.?|botellas?|cajas?|potes?|bolsas?|latas?)?\s*[xX×]\s*(\d+(?:[.,]\d+)?)\s*(kg|g|gr|l|lt|lts|ml|cc)\b",
    re.IGNORECASE,
)
_PACK_CU_RE = re.compile(
    r"(?:pack\s+)?(\d+)\s*(?:un(?:id(?:ades)?)?\.?|botellas?|cajas?|potes?|bolsas?|latas?|sachets?|sobres?)\s*(?:de\s*)?(\d+(?:[.,]\d+)?)\s*(kg|g|gr|l|lt|lts|ml|cc)\s*(?:c/u\b)?",
    re.IGNORECASE,
)
_SINGLE_MEASURE_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(kg|g|gr|l|lt|lts|ml|cc)\b",
    re.IGNORECASE,
)


def _normalize_measure(value: float, unit_raw: str) -> tuple[float, str]:
    unit = unit_raw.lower()
    if unit == "kg":
        return round(value * 1000.0, 2), "g"
    if unit in ("g", "gr"):
        return round(value, 2), "g"
    if unit in ("l", "lt", "lts"):
        return round(value * 1000.0, 2), "ml"
    return round(value, 2), "ml"


_UNIT_PRICE_MEASURE_RE = re.compile(
    r"\$\s*([\d.]+)\s*(?:x|\/|por)\s*(\d+(?:[.,]\d+)?)?\s*(kg|g|gr|l|lt|lts|ml|cc)\b",
    re.IGNORECASE,
)


def parse_net_content(
    name: str | None,
    unit_price: str | None = None,
    price_current: int | float | None = None,
) -> tuple[float | None, str | None]:
    """Extract normalized net content (value, 'g'|'ml') from product name or unit_price fallback."""
    if not name and not unit_price:
        return None, None
    name = name or ""

    multi = _MULTIPACK_RE.search(name)
    if multi:
        count = int(multi.group(1))
        qty = float(multi.group(2).replace(",", "."))
        return _normalize_measure(count * qty, multi.group(3))

    matches = list(_SINGLE_MEASURE_RE.finditer(name))
    pack_cu = _PACK_CU_RE.search(name)
    if pack_cu and len(matches) == 1:
        count = int(pack_cu.group(1))
        qty = float(pack_cu.group(2).replace(",", "."))
        # Only multiply if qty appears to be a single-unit size (e.g. <= 350g/ml or explicit c/u)
        unit_norm_val, unit_norm_str = _normalize_measure(qty, pack_cu.group(3))
        if "c/u" in name.lower() or unit_norm_val <= 350.0:
            return round(count * unit_norm_val, 2), unit_norm_str

    if matches:
        last = matches[-1]
        qty = float(last.group(1).replace(",", "."))
        norm_val, norm_unit = _normalize_measure(qty, last.group(2))
        low_name = name.lower()
        if len(matches) == 1 and "total" not in low_name:
            # 1. Explicit multiplier: "Pack X2 Bolsas ... 1000g"
            m_pack_x = re.search(r"\b(?:multi)?pack\s*(?:de\s*)?[xX×]\s*(\d+)\b", name, re.IGNORECASE)
            if m_pack_x:
                count = int(m_pack_x.group(1))
                if 2 <= count <= 36 and ("c/u" in low_name or norm_val <= 1500.0):
                    return round(count * norm_val, 2), norm_unit

            # 2. Prefix count with unit noun: "Pack 6 un. Yogurt Batido ... 115 g" / "Pack 12 un. ... 1 L"
            m_pack_un = re.search(
                r"\b(?:multi)?pack\s*(?:de\s*)?(\d+)\s*(un(?:id(?:ades)?)?\.?|botellas?|cajas?|potes?|bolsas?|latas?|sachets?|sobres?)\b",
                name,
                re.IGNORECASE,
            )
            if m_pack_un:
                count = int(m_pack_un.group(1))
                noun = m_pack_un.group(2).lower()
                raw_unit = last.group(2).lower()
                is_standard_1_unit = norm_val == 1000.0 and raw_unit in ("l", "lt", "lts", "kg") and noun.startswith("un")
                if 2 <= count <= 36 and ("c/u" in low_name or norm_val <= 350.0 or is_standard_1_unit):
                    return round(count * norm_val, 2), norm_unit

            # 3. Trailing unit count after measure: "Helado ... Multipack 60 ml 5 un." / "Multipack 52 g 21 un."
            # Require an explicit pack/multipack/c/u hint so items like "Pan Pita 300 g 8 un."
            # or "Salchicha 250 g 5 un." (total package weight + unit count) are NOT multiplied.
            m_trail_un = re.search(
                r"\b\d+(?:[.,]\d+)?\s*(?:kg|g|gr|l|lt|lts|ml|cc)\s+(?:(?:drenad[oa]|escurrid[oa]|net[oa])\s+)?(\d+)\s*un(?:id(?:ades)?)?\.?\b",
                name,
                re.IGNORECASE,
            )
            if m_trail_un:
                count = int(m_trail_un.group(1))
                has_pack_hint = bool(re.search(r"\b(?:multi|tri|bi|four)?pack\b", low_name)) or "c/u" in low_name
                if 2 <= count <= 36 and has_pack_hint and ("c/u" in low_name or norm_val <= 350.0):
                    return round(count * norm_val, 2), norm_unit
        return norm_val, norm_unit

    if unit_price and price_current is not None:
        try:
            price_val = float(price_current)
        except (TypeError, ValueError):
            price_val = 0.0
        m_up = _UNIT_PRICE_MEASURE_RE.search(unit_price)
        if m_up and price_val > 0:
            up_price = parse_clp_price(m_up.group(1))
            if up_price and up_price > 0:
                mult = float(m_up.group(2).replace(",", ".")) if m_up.group(2) else 1.0
                base_qty, norm_unit = _normalize_measure(mult, m_up.group(3))
                derived = round((price_val / float(up_price)) * base_qty, 2)
                if 1.0 <= derived <= 50000.0:
                    return derived, norm_unit

    return None, None


def _gs1_check_digit(digits: str) -> str:
    """Compute GS1 Mod-10 check digit for a numeric payload (without check digit)."""
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        weight = 3 if idx % 2 == 0 else 1
        total += int(ch) * weight
    return str((10 - (total % 10)) % 10)


def _has_valid_gs1_check_digit(code: str) -> bool:
    return len(code) >= 2 and code.isdigit() and _gs1_check_digit(code[:-1]) == code[-1]


def normalize_gtin(raw_value: Any) -> str | None:
    """Normalize a standard GTIN/EAN/UPC-A string to a canonical 13-digit EAN-13, or None."""
    if raw_value is None:
        return None
    digits = re.sub(r"\D", "", str(raw_value))
    if not digits:
        return None

    if len(digits) == 14 and digits.startswith("0"):
        digits = digits[1:]

    if len(digits) == 13:
        return digits if _has_valid_gs1_check_digit(digits) else None

    if len(digits) == 12:
        if not _has_valid_gs1_check_digit(digits):
            return None
        ean13 = f"0{digits}"
        return ean13 if _has_valid_gs1_check_digit(ean13) else None

    return None


# Versioned explicit mapping of verified Walmart/Lider SKUs -> canonical 13-digit EAN-13.
# Only exact, empirically verified product+presentation pairs belong here.
VERIFIED_WALMART_SKU_TO_EAN: dict[str, str] = {
    # Paso 0 (2026-11-19): Leche Colun Entera 1 L (Lider sku=00780292077754 == Jumbo gtin=7802920777542)
    "00780292077754": "7802920777542",
}


def normalize_walmart_sku_to_ean(raw_sku: Any) -> str | None:
    """Map a Walmart/Lider SKU to a canonical 13-digit EAN-13 only via verified explicit mappings."""
    if raw_sku is None:
        return None
    digits = re.sub(r"\D", "", str(raw_sku))
    if not digits:
        return None
    return VERIFIED_WALMART_SKU_TO_EAN.get(digits)


_IN_STOCK_SCHEMA_TOKENS = frozenset({"instock", "instoreonly", "onlineonly", "limitedavailability"})
_OUT_OF_STOCK_SCHEMA_TOKENS = frozenset({"outofstock", "soldout", "discontinued", "preorder", "backorder"})


def parse_schema_availability(raw_availability: Any) -> bool | None:
    """Parse Schema.org Offer.availability URL/string into True, False, or None if unknown."""
    if not raw_availability or not isinstance(raw_availability, str):
        return None
    token = raw_availability.strip().rsplit("/", 1)[-1].lower()
    if token in _IN_STOCK_SCHEMA_TOKENS:
        return True
    if token in _OUT_OF_STOCK_SCHEMA_TOKENS:
        return False
    return None


def build_canonical_key(
    brand: str | None,
    name: str | None,
    net_value: float | None,
    net_unit: str | None,
) -> str | None:
    """Build a normalized key for cross-supermarket product matching."""
    if not name:
        return None
    parts = [brand or "", name]
    if net_value and net_unit:
        parts.append(f"{int(net_value) if net_value.is_integer() else net_value}{net_unit}")
    raw = " ".join(parts).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return slug[:120] or None
