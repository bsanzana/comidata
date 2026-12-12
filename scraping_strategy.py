"""Open-source scraping strategy engine built on Scrapling, BrowserForge, Tenacity, and SQLite."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from browserforge.headers import HeaderGenerator
from scrapling import Selector
from scrapling.fetchers import FetcherSession, StealthySession
from tenacity import (
    Retrying,
    retry_if_not_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from parsers import (
    BlockDetectedError,
    detect_block,
    ensure_not_blocked,
    extract_json_ld,
    parse_next_data,
)

logger = logging.getLogger("lider.strategy")

TRANSIENT_HTTP_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})


class TransientFetchError(RuntimeError):
    """Raised on transient HTTP status codes (429/5xx) or network errors that should be retried."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ChileanHeaderBuilder:
    """Generates coherent Chilean Spanish Chrome headers and chains Referer organically."""

    def __init__(
        self,
        base_referer: str = "https://www.lider.cl/",
        locale: tuple[str, ...] = ("es-CL", "es"),
        pdp_path_marker: str = "/ip/",
    ) -> None:
        self._generator = HeaderGenerator(browser="chrome", locale=locale)
        self._base_headers: dict[str, str] = self._generator.generate()
        self.base_referer = base_referer
        self.pdp_path_marker = pdp_path_marker
        self.current_referer: str | None = base_referer
        self.last_listing_url: str | None = base_referer

    def rotate_fingerprint(self) -> dict[str, str]:
        """Regenerate base browser fingerprint headers while keeping es-CL locale."""
        self._base_headers = self._generator.generate()
        return dict(self._base_headers)

    def record_navigation(self, target_url: str) -> None:
        """Advance the Referer chain after a navigation to target_url completes."""
        self.current_referer = target_url
        if self.pdp_path_marker not in target_url:
            self.last_listing_url = target_url

    def build_headers(
        self,
        target_url: str,
        referer: str | None = None,
        update_referer: bool = True,
    ) -> dict[str, str]:
        """Build coherent navigation headers for target_url and optionally update Referer chain."""
        headers = dict(self._base_headers)
        headers["Accept-Language"] = "es-CL,es;q=0.9,en;q=0.8"
        headers["Upgrade-Insecure-Requests"] = "1"
        headers["Sec-Fetch-Dest"] = "document"
        headers["Sec-Fetch-Mode"] = "navigate"
        headers["Sec-Fetch-User"] = "?1"

        effective_referer = referer
        if effective_referer is None:
            if self.pdp_path_marker in target_url and self.last_listing_url:
                effective_referer = self.last_listing_url
            else:
                effective_referer = self.current_referer

        if effective_referer and effective_referer != target_url:
            headers["Referer"] = effective_referer
            ref_host = urlparse(effective_referer).netloc.lower()
            tgt_host = urlparse(target_url).netloc.lower()
            if ref_host and tgt_host and ref_host == tgt_host:
                headers["Sec-Fetch-Site"] = "same-origin"
            else:
                headers["Sec-Fetch-Site"] = "cross-site"
        else:
            headers.pop("Referer", None)
            headers["Sec-Fetch-Site"] = "none"

        if update_referer:
            self.record_navigation(target_url)

        return headers


class CookieStore:
    """Persists and restores session cookies in JSON format across runs."""

    def __init__(self, cookie_file: Path | str = Path(".browser_profile/cookies.json")) -> None:
        self.cookie_file = Path(cookie_file)

    def load(self) -> dict[str, str]:
        """Load saved key-value cookies from disk."""
        if not self.cookie_file.exists():
            return {}
        try:
            data = json.loads(self.cookie_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items() if k and v is not None}
            if isinstance(data, list):
                return {
                    str(item["name"]): str(item["value"])
                    for item in data
                    if isinstance(item, dict) and item.get("name") and item.get("value") is not None
                }
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not read cookie file %s: %s", self.cookie_file, exc)
        return {}

    def save(self, cookies: dict[str, str]) -> None:
        """Persist key-value cookies to disk."""
        if not cookies:
            return
        try:
            self.cookie_file.parent.mkdir(parents=True, exist_ok=True)
            merged = self.load()
            merged.update({str(k): str(v) for k, v in cookies.items() if k and v is not None})
            self.cookie_file.write_text(
                json.dumps(merged, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("Could not save cookie file %s: %s", self.cookie_file, exc)

    def apply_to_session(self, session: Any, domain: str = ".lider.cl") -> int:
        """Inject stored cookies into a Scrapling FetcherSession or StealthySession."""
        cookies = self.load()
        if not cookies:
            return 0

        context = getattr(session, "context", None)
        if context is not None and hasattr(context, "add_cookies"):
            payload = [
                {"name": name, "value": val, "domain": domain, "path": "/"}
                for name, val in cookies.items()
            ]
            context.add_cookies(payload)
            return len(payload)

        curl_session = getattr(session, "_curl_session", None) or getattr(
            getattr(session, "_client", None), "_curl_session", None
        )
        if curl_session is not None and hasattr(curl_session, "cookies"):
            for name, val in cookies.items():
                curl_session.cookies.set(name, val, domain=domain)
            return len(cookies)

        return 0

    def extract_from_session(self, session: Any) -> dict[str, str]:
        """Extract current cookies from an active Scrapling session and persist them."""
        extracted: dict[str, str] = {}

        context = getattr(session, "context", None)
        if context is not None and hasattr(context, "cookies"):
            try:
                for item in context.cookies() or []:
                    if isinstance(item, dict) and item.get("name") and item.get("value") is not None:
                        extracted[str(item["name"])] = str(item["value"])
            except Exception as exc:
                logger.debug("Could not extract cookies from browser context: %s", exc)

        curl_session = getattr(session, "_curl_session", None) or getattr(
            getattr(session, "_client", None), "_curl_session", None
        )
        if curl_session is not None and hasattr(curl_session, "cookies"):
            try:
                for name, val in dict(curl_session.cookies).items():
                    if name and val is not None:
                        extracted[str(name)] = str(val)
            except Exception as exc:
                logger.debug("Could not extract cookies from curl_cffi session: %s", exc)

        if extracted:
            self.save(extracted)
        return extracted


class SQLiteResponseCache:
    """Disk-backed SQLite cache for validated (non-blocked) HTML responses with TTL."""

    def __init__(
        self,
        db_path: Path | str = Path("data/http_cache.sqlite"),
        ttl_s: int = 3600,
        block_detector: Callable[[Selector], str | None] = detect_block,
    ) -> None:
        self.db_path = Path(db_path)
        self.ttl_s = int(ttl_s)
        self._block_detector = block_detector
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            conn.execute("PRAGMA journal_mode=DELETE")
        return conn

    def _init_db(self) -> None:
        if self.ttl_s <= 0:
            return
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS http_cache (
                    url TEXT PRIMARY KEY,
                    status INTEGER NOT NULL,
                    html TEXT NOT NULL,
                    fetched_at REAL NOT NULL
                )
                """
            )
            conn.commit()

    def get(self, url: str, adaptive: bool = True) -> Selector | None:
        """Return cached Selector if present, unexpired, and unblocked."""
        if self.ttl_s <= 0:
            return None
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status, html, fetched_at FROM http_cache WHERE url = ?",
                (url,),
            ).fetchone()
            if not row:
                return None
            status, html, fetched_at = int(row[0]), str(row[1]), float(row[2])
            if now - fetched_at > self.ttl_s or status != 200 or not html.strip():
                conn.execute("DELETE FROM http_cache WHERE url = ?", (url,))
                conn.commit()
                return None

        page = Selector(html, url=url, adaptive=adaptive)
        if self._block_detector(page) is not None:
            with self._connect() as conn:
                conn.execute("DELETE FROM http_cache WHERE url = ?", (url,))
                conn.commit()
            return None
        page.fetched_at = datetime.fromtimestamp(fetched_at, tz=timezone.utc).isoformat()  # type: ignore[attr-defined]
        return page

    def invalidate(self, url: str) -> None:
        """Delete a cached entry for url if present."""
        if self.ttl_s <= 0:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM http_cache WHERE url = ?", (url,))
            conn.commit()

    def purge_expired(self, now: float | None = None) -> int:
        """Delete all expired cache rows and return the number of rows deleted."""
        if self.ttl_s <= 0:
            return 0
        cutoff = (time.time() if now is None else now) - self.ttl_s
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM http_cache WHERE fetched_at < ?", (cutoff,))
            conn.commit()
            return int(cur.rowcount or 0)

    def set(self, url: str, page_or_html: Selector | str, status: int = 200) -> bool:
        """Cache HTML only if HTTP status is 200 and no anti-bot block is present."""
        if self.ttl_s <= 0 or status != 200:
            return False

        if isinstance(page_or_html, Selector):
            page = page_or_html
            html = getattr(page, "html_content", None) or str(page)
        else:
            html = str(page_or_html or "")
            if not html.strip():
                return False
            page = Selector(html, url=url)

        if not html.strip() or self._block_detector(page) is not None:
            return False

        now = time.time()
        with self._connect() as conn:
            conn.execute("DELETE FROM http_cache WHERE fetched_at < ?", (now - self.ttl_s,))
            conn.execute(
                """
                INSERT INTO http_cache (url, status, html, fetched_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    status = excluded.status,
                    html = excluded.html,
                    fetched_at = excluded.fetched_at
                """,
                (url, int(status), html, now),
            )
            conn.commit()
        return True


def is_page_hydrated(page: Selector) -> bool:
    """Return True if the response contains hydrated Next.js data, JSON-LD, or product DOM nodes."""
    next_data = parse_next_data(page)
    if isinstance(next_data, dict) and next_data.get("props"):
        return True

    for ld in extract_json_ld(page):
        if ld.get("@type") in ("Product", "ItemList"):
            return True

    if page.css('[data-item-id], [data-testid="list-view"] > div, a[href*="/ip/"], table'):
        return True

    return False


class SmartScraplingClient:
    """Multi-tier open-source scraping client supporting http, browser, and auto fallback modes."""

    def __init__(
        self,
        mode: str = "auto",
        headless: bool = True,
        user_data_dir: Path | str | None = Path(".browser_profile"),
        cache_db_path: Path | str | None = Path("data/http_cache.sqlite"),
        cache_ttl_s: int = 3600,
        timeout_s: float = 25.0,
        adaptive: bool = True,
        max_retries: int = 3,
        retry_min_wait_s: float = 1.0,
        retry_max_wait_s: float = 8.0,
        warmup: bool = True,
        warmup_url: str = "https://www.lider.cl/",
        cookie_domain: str = ".lider.cl",
        pdp_path_marker: str = "/ip/",
        block_detector: Callable[[Selector], str | None] = detect_block,
        is_hydrated_fn: Callable[[Selector], bool] = is_page_hydrated,
        http_session_factory: Callable[[], Any] | None = None,
        browser_session_factory: Callable[[], Any] | None = None,
    ) -> None:
        if mode not in ("auto", "http", "browser"):
            raise ValueError(f"Unsupported mode: {mode!r}. Expected 'auto', 'http', or 'browser'.")

        self.mode = mode
        self.headless = headless
        self.user_data_dir = Path(user_data_dir) if user_data_dir else None
        self.timeout_s = timeout_s
        self.adaptive = adaptive
        self.max_retries = max(1, int(max_retries))
        self.retry_min_wait_s = max(0.0, float(retry_min_wait_s))
        self.retry_max_wait_s = max(self.retry_min_wait_s, float(retry_max_wait_s))
        self.warmup = warmup
        self.warmup_url = warmup_url
        self.cookie_domain = cookie_domain
        self._block_detector = block_detector
        self._is_hydrated_fn = is_hydrated_fn

        self.header_builder = ChileanHeaderBuilder(base_referer=warmup_url, pdp_path_marker=pdp_path_marker)
        cookie_path = (self.user_data_dir / "cookies.json") if self.user_data_dir else Path(".browser_profile/cookies.json")
        self.cookie_store = CookieStore(cookie_file=cookie_path)
        self.cache = (
            SQLiteResponseCache(db_path=cache_db_path, ttl_s=cache_ttl_s, block_detector=block_detector)
            if cache_db_path is not None and cache_ttl_s > 0
            else None
        )

        self._http_session_factory = http_session_factory
        self._browser_session_factory = browser_session_factory
        self._http_ctx: Any = None
        self._http_session: Any = None
        self._browser_ctx: Any = None
        self._browser_session: Any = None
        self._warmed_up = False
        self._last_fetch_blocked = False

    def __enter__(self) -> "SmartScraplingClient":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close(save_cookies=(exc_type is None and not self._last_fetch_blocked))

    def close(self, save_cookies: bool = True) -> None:
        """Persist cookies (if session was not blocked) and close any active HTTP or Browser sessions."""
        should_save = save_cookies and not self._last_fetch_blocked
        for session, ctx in ((self._http_session, self._http_ctx), (self._browser_session, self._browser_ctx)):
            if session is not None and should_save:
                try:
                    self.cookie_store.extract_from_session(session)
                except Exception:
                    pass
            if ctx is not None and hasattr(ctx, "__exit__"):
                try:
                    ctx.__exit__(None, None, None)
                except Exception as exc:
                    logger.debug("Error closing session: %s", exc)
        self._http_session = None
        self._http_ctx = None
        self._browser_session = None
        self._browser_ctx = None

    def _get_http_session(self) -> Any:
        if self._http_session is None:
            if self._http_session_factory is not None:
                ctx = self._http_session_factory()
            else:
                ctx = FetcherSession(
                    impersonate="chrome",
                    stealthy_headers=False,
                    retries=1,
                    retry_delay=2,
                    follow_redirects=True,
                )
            self._http_ctx = ctx
            self._http_session = ctx.__enter__() if hasattr(ctx, "__enter__") else ctx
            self.cookie_store.apply_to_session(self._http_session, domain=self.cookie_domain)
        return self._http_session

    def _get_browser_session(self) -> Any:
        if self._browser_session is None:
            if self._browser_session_factory is not None:
                ctx = self._browser_session_factory()
            else:
                browser_kwargs: dict[str, Any] = {
                    "headless": self.headless,
                    "locale": "es-CL",
                    "timezone_id": "America/Santiago",
                    "block_webrtc": True,
                    "hide_canvas": True,
                    "google_search": False,
                    "retries": 1,
                    "retry_delay": 3,
                }
                if self.user_data_dir:
                    self.user_data_dir.mkdir(parents=True, exist_ok=True)
                    browser_kwargs["user_data_dir"] = str(self.user_data_dir)
                ctx = StealthySession(**browser_kwargs)
            self._browser_ctx = ctx
            self._browser_session = ctx.__enter__() if hasattr(ctx, "__enter__") else ctx
            self.cookie_store.apply_to_session(self._browser_session, domain=self.cookie_domain)
        return self._browser_session

    def _apply_headers_to_http_session(self, session: Any, headers: dict[str, str]) -> None:
        if hasattr(session, "_default_headers") and isinstance(session._default_headers, dict):
            if "Referer" not in headers:
                session._default_headers.pop("Referer", None)
                session._default_headers.pop("referer", None)
            session._default_headers.update(headers)
        curl_session = getattr(session, "_curl_session", None) or getattr(
            getattr(session, "_client", None), "_curl_session", None
        )
        if curl_session is not None and hasattr(curl_session, "headers"):
            if "Referer" not in headers:
                curl_session.headers.pop("Referer", None)
                curl_session.headers.pop("referer", None)
            curl_session.headers.update(headers)

    def _ensure_not_blocked(self, page: Selector) -> None:
        reason = self._block_detector(page)
        if reason:
            self._last_fetch_blocked = True
            raise BlockDetectedError(reason)

    def _maybe_warmup_http(self, session: Any) -> None:
        if self._warmed_up or not self.warmup or not self.warmup_url:
            return
        self._warmed_up = True
        try:
            headers = self.header_builder.build_headers(self.warmup_url, referer="", update_referer=False)
            self._apply_headers_to_http_session(session, headers)
            resp = session.get(
                self.warmup_url,
                headers=headers,
                timeout=min(10.0, self.timeout_s),
                selector_config={"adaptive": self.adaptive},
            )
            if self._block_detector(resp) is None:
                self.header_builder.record_navigation(self.warmup_url)
                self.cookie_store.extract_from_session(session)
        except Exception as exc:
            logger.debug("Warm-up request to %s skipped: %s", self.warmup_url, exc)

    def _fetch_http_with_retry(self, url: str, headers: dict[str, str] | None = None) -> Any:
        session = self._get_http_session()
        self._maybe_warmup_http(session)
        req_headers = headers if headers is not None else self.header_builder.build_headers(url, update_referer=False)
        self._apply_headers_to_http_session(session, req_headers)

        retrying = Retrying(
            stop=stop_after_attempt(self.max_retries),
            wait=wait_random_exponential(min=self.retry_min_wait_s, max=self.retry_max_wait_s),
            retry=retry_if_not_exception_type(BlockDetectedError),
            reraise=True,
        )

        for attempt in retrying:
            with attempt:
                page = session.get(
                    url,
                    headers=req_headers,
                    timeout=self.timeout_s,
                    selector_config={"adaptive": self.adaptive},
                )
                self._ensure_not_blocked(page)
                status = int(getattr(page, "status", 200) or 200)
                if status in TRANSIENT_HTTP_STATUSES:
                    raise TransientFetchError(f"Transient HTTP {status} on {url}", status_code=status)
                self._last_fetch_blocked = False
                page.fetched_at = datetime.now(timezone.utc).isoformat()  # type: ignore[attr-defined]
                self.cookie_store.extract_from_session(session)
                return page

    def _fetch_browser(self, url: str, headers: dict[str, str] | None = None) -> Any:
        session = self._get_browser_session()
        req_headers = headers if headers is not None else self.header_builder.build_headers(url, update_referer=False)
        extra: dict[str, str] = {"Accept-Language": req_headers["Accept-Language"]}
        if "Referer" in req_headers:
            extra["Referer"] = req_headers["Referer"]

        context = getattr(session, "context", None)
        if context is not None and hasattr(context, "set_extra_http_headers"):
            try:
                context.set_extra_http_headers(extra)
            except Exception:
                pass

        page = session.fetch(
            url,
            timeout=int(self.timeout_s * 1000),
            load_dom=True,
            network_idle=True,
            google_search=False,
            extra_headers=extra,
            selector_config={"adaptive": self.adaptive},
        )
        self._ensure_not_blocked(page)
        self._last_fetch_blocked = False
        page.fetched_at = datetime.now(timezone.utc).isoformat()  # type: ignore[attr-defined]
        self.cookie_store.extract_from_session(session)
        return page

    def fetch(self, url: str, use_cache: bool = True) -> Any:
        """Fetch URL using cache, HTTP fast path, and/or Browser fallback depending on mode."""
        if use_cache and self.cache is not None:
            cached = self.cache.get(url, adaptive=self.adaptive)
            if cached is not None:
                logger.debug("Cache hit for %s", url)
                self.header_builder.record_navigation(url)
                return cached

        headers = self.header_builder.build_headers(url, update_referer=False)
        page: Any = None
        if self.mode == "http":
            page = self._fetch_http_with_retry(url, headers=headers)
        elif self.mode == "browser":
            page = self._fetch_browser(url, headers=headers)
        else:
            # auto mode: try fast HTTP path first; stop immediately on BlockDetectedError;
            # fall back to StealthySession if response is unhydrated or HTTP fails transiently.
            try:
                page = self._fetch_http_with_retry(url, headers=headers)
                http_status = int(getattr(page, "status", 200) or 200)
                if http_status not in (404, 410) and not self._is_hydrated_fn(page):
                    logger.info("HTTP response for %s is not hydrated; falling back to StealthySession", url)
                    page = self._fetch_browser(url, headers=headers)
            except BlockDetectedError:
                raise
            except Exception as exc:
                logger.info("HTTP fetch failed for %s (%s); falling back to StealthySession", url, exc)
                page = self._fetch_browser(url, headers=headers)

        self.header_builder.record_navigation(url)
        status = int(getattr(page, "status", 200) or 200)
        if use_cache and self.cache is not None and status == 200:
            self.cache.set(url, page, status=status)

        return page
