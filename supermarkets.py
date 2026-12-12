"""SupermarketAdapter protocol and concrete implementations for Lider.cl and Jumbo.cl."""

from __future__ import annotations

from typing import Protocol
from urllib.parse import parse_qs, quote_plus, urlencode, urlparse, urlunparse

from scrapling import Selector

from jumbo_parsers import (
    detect_jumbo_block,
    extract_jumbo_product_details,
    extract_jumbo_search_pagination,
    extract_jumbo_search_products,
    is_jumbo_hydrated,
)
from parsers import (
    ProductRecord,
    detect_block,
    extract_product_details,
    extract_search_pagination,
    extract_search_products,
)
from scraping_strategy import is_page_hydrated


class SupermarketAdapter(Protocol):
    slug: str
    name: str
    base_url: str
    cookie_domain: str
    warmup_url: str
    pdp_path_marker: str
    user_data_dir: str
    cache_db_name: str

    def build_search_url(self, query: str) -> str: ...
    def build_page_url(self, base_url: str, page_num: int) -> str: ...
    def is_pdp_url(self, url: str) -> bool: ...
    def detect_block(self, page: Selector) -> str | None: ...
    def is_hydrated(self, page: Selector) -> bool: ...
    def extract_search_products(
        self, page: Selector, limit: int | None = None, adaptive: bool = True
    ) -> list[ProductRecord]: ...
    def extract_search_pagination(self, page: Selector) -> dict[str, int]: ...
    def extract_product_details(
        self, page: Selector, record: ProductRecord | None = None
    ) -> ProductRecord: ...


def _append_page_query(base_url: str, page_num: int) -> str:
    if page_num <= 1:
        return base_url
    parsed = urlparse(base_url)
    qs = parse_qs(parsed.query)
    qs["page"] = [str(page_num)]
    return urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))


class LiderAdapter:
    slug = "lider"
    name = "Lider"
    base_url = "https://www.lider.cl"
    cookie_domain = ".lider.cl"
    warmup_url = "https://www.lider.cl/"
    pdp_path_marker = "/ip/"
    user_data_dir = ".browser_profile"
    cache_db_name = "http_cache_lider.sqlite"

    def build_search_url(self, query: str) -> str:
        return f"{self.base_url}/search?q={quote_plus(query)}"

    def build_page_url(self, base_url: str, page_num: int) -> str:
        return _append_page_query(base_url, page_num)

    def is_pdp_url(self, url: str) -> bool:
        return self.pdp_path_marker in url

    def detect_block(self, page: Selector) -> str | None:
        return detect_block(page)

    def is_hydrated(self, page: Selector) -> bool:
        return is_page_hydrated(page)

    def extract_search_products(
        self, page: Selector, limit: int | None = None, adaptive: bool = True
    ) -> list[ProductRecord]:
        return extract_search_products(page, base_url=self.base_url, limit=limit, adaptive=adaptive)

    def extract_search_pagination(self, page: Selector) -> dict[str, int]:
        return extract_search_pagination(page)

    def extract_product_details(
        self, page: Selector, record: ProductRecord | None = None
    ) -> ProductRecord:
        return extract_product_details(page, record=record)


class JumboAdapter:
    slug = "jumbo"
    name = "Jumbo"
    base_url = "https://www.jumbo.cl"
    cookie_domain = ".jumbo.cl"
    warmup_url = "https://www.jumbo.cl/"
    pdp_path_marker = "/p"
    user_data_dir = ".browser_profile_jumbo"
    cache_db_name = "http_cache_jumbo.sqlite"

    def build_search_url(self, query: str) -> str:
        return f"{self.base_url}/busqueda?ft={quote_plus(query)}"

    def build_page_url(self, base_url: str, page_num: int) -> str:
        return _append_page_query(base_url, page_num)

    def is_pdp_url(self, url: str) -> bool:
        return urlparse(url).path.rstrip("/").endswith("/p")

    def detect_block(self, page: Selector) -> str | None:
        return detect_jumbo_block(page)

    def is_hydrated(self, page: Selector) -> bool:
        return is_jumbo_hydrated(page)

    def extract_search_products(
        self, page: Selector, limit: int | None = None, adaptive: bool = True
    ) -> list[ProductRecord]:
        return extract_jumbo_search_products(page, base_url=self.base_url, limit=limit, adaptive=adaptive)

    def extract_search_pagination(self, page: Selector) -> dict[str, int]:
        return extract_jumbo_search_pagination(page)

    def extract_product_details(
        self, page: Selector, record: ProductRecord | None = None
    ) -> ProductRecord:
        return extract_jumbo_product_details(page, record=record)


ADAPTERS: dict[str, SupermarketAdapter] = {
    "lider": LiderAdapter(),
    "jumbo": JumboAdapter(),
}
