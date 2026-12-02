from dataclasses import dataclass
import logging
import time
from typing import Dict, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from django.conf import settings

from .url_utils import is_safe_public_url


logger = logging.getLogger('djangoapp.scraping')


@dataclass
class HttpResponsePayload:
    url: str
    final_url: str
    status_code: int
    text: str
    headers: Dict[str, str]
    content_type: str


class PoliteHttpClient:
    """Rate-limited, robots.txt-aware HTTP client with timeouts, retries, and size limits."""

    MAX_RESPONSE_BYTES = 5 * 1024 * 1024  # 5 MB upper cap

    def __init__(self, session: Optional[requests.Session] = None):
        cfg = getattr(settings, 'SCRAPING_SETTINGS', {})
        self.user_agent = cfg.get('USER_AGENT', 'BengaluruTechEventsBot/1.0')
        self.timeout = int(cfg.get('REQUEST_TIMEOUT', 15))
        self.default_rate_limit = float(cfg.get('DEFAULT_RATE_LIMIT_SECONDS', 1.5))
        self.respect_robots = bool(cfg.get('RESPECT_ROBOTS_TXT', True))
        self.max_retries = int(cfg.get('MAX_RETRIES', 2))
        self.verify_ssl = bool(cfg.get('VERIFY_SSL', True))

        self.session = session or requests.Session()
        self.session.headers.setdefault('User-Agent', self.user_agent)
        self.session.headers.setdefault('Accept-Language', 'en-IN,en;q=0.9')

        self._last_request_by_host: Dict[str, float] = {}
        self._robots_cache: Dict[str, Optional[RobotFileParser]] = {}

    def can_fetch(self, url: str, check_robots: bool = True) -> bool:
        """Return True if URL passes SSRF guard and is permitted by robots.txt."""
        is_safe, reason = is_safe_public_url(url)
        if not is_safe:
            logger.warning("Blocked unsafe URL %s: %s", url, reason)
            return False

        if not (self.respect_robots and check_robots):
            return True

        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_cache:
            self._robots_cache[origin] = self._load_robots_parser(origin)

        parser = self._robots_cache[origin]
        if parser is None:
            return True
        return parser.can_fetch(self.user_agent, url)

    def _load_robots_parser(self, origin: str) -> Optional[RobotFileParser]:
        robots_url = f"{origin}/robots.txt"
        try:
            resp = self.session.get(robots_url, timeout=min(self.timeout, 8), verify=self.verify_ssl)
            if resp.status_code >= 400:
                return None
            parser = RobotFileParser()
            parser.set_url(robots_url)
            parser.parse(resp.text.splitlines())
            return parser
        except Exception as exc:
            logger.debug("Unable to fetch robots.txt at %s (%s); allowing cautious crawl", robots_url, exc)
            return None

    def _throttle(self, host: str, rate_limit_seconds: float) -> None:
        delay = max(0.0, rate_limit_seconds)
        last_ts = self._last_request_by_host.get(host)
        if last_ts is not None and delay > 0:
            elapsed = time.monotonic() - last_ts
            if elapsed < delay:
                time.sleep(delay - elapsed)
        self._last_request_by_host[host] = time.monotonic()

    def get(
        self,
        url: str,
        *,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, str]] = None,
        rate_limit_seconds: Optional[float] = None,
        check_robots: bool = True,
        timeout: Optional[int] = None,
    ) -> HttpResponsePayload:
        """Execute a GET request respecting SSRF checks, robots.txt, throttling, and bounded retries."""
        is_safe, reason = is_safe_public_url(url)
        if not is_safe:
            raise ValueError(f"Unsafe target URL rejected: {reason}")

        if not self.can_fetch(url, check_robots=check_robots):
            raise PermissionError(f"Blocked by robots.txt policy: {url}")

        parsed = urlparse(url)
        rate = self.default_rate_limit if rate_limit_seconds is None else rate_limit_seconds
        req_timeout = timeout or self.timeout

        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            self._throttle(parsed.netloc, rate)
            try:
                resp = self.session.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=req_timeout,
                    verify=self.verify_ssl,
                    allow_redirects=True,
                )
                # Validate final URL after redirects against SSRF rules
                safe_final, final_reason = is_safe_public_url(resp.url or url)
                if not safe_final:
                    raise ValueError(f"Unsafe redirect target rejected: {final_reason}")

                if resp.status_code in (429, 502, 503, 504) and attempt < self.max_retries:
                    time.sleep(min(2.0 ** attempt, 4.0))
                    continue

                resp.raise_for_status()
                raw_text = resp.text or ''
                if len(raw_text.encode('utf-8', errors='ignore')) > self.MAX_RESPONSE_BYTES:
                    raw_text = raw_text[: self.MAX_RESPONSE_BYTES]

                return HttpResponsePayload(
                    url=url,
                    final_url=resp.url or url,
                    status_code=resp.status_code,
                    text=raw_text,
                    headers=dict(resp.headers),
                    content_type=(resp.headers.get('Content-Type') or '').lower(),
                )
            except (requests.RequestException, ValueError) as exc:
                last_exc = exc
                if attempt < self.max_retries and isinstance(exc, requests.RequestException):
                    time.sleep(min(1.5 * (attempt + 1), 3.0))
                    continue
                break

        raise last_exc if last_exc else RuntimeError(f"Failed to fetch {url}")
