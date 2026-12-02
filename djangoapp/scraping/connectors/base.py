from abc import ABC, abstractmethod
from dataclasses import dataclass
import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from ..extractors.html_extractor import extract_clean_visible_text
from ..schemas import ExtractedEventCandidate
from ..utils.http_client import PoliteHttpClient
from ..utils.url_utils import canonicalize_url, is_safe_public_url, resolve_url


logger = logging.getLogger('djangoapp.scraping')


@dataclass
class DiscoveredTarget:
    """Single URL or inline event payload discovered during a source's discovery phase."""

    url: str
    canonical_url: str
    discovery_method: str = 'listing'
    inline_candidate: Optional[ExtractedEventCandidate] = None


class BaseConnector(ABC):
    """Abstract base class shared across all source connectors."""

    def __init__(self, source: Any, http_client: Optional[PoliteHttpClient] = None):
        self.source = source
        self.config: Dict[str, Any] = source.config_json or {}
        self.http_client = http_client or PoliteHttpClient()

    @abstractmethod
    def discover(self, limit: int = 15) -> List[DiscoveredTarget]:
        """Discover candidate event targets (URLs or inline events) from configured endpoints."""

    @abstractmethod
    def extract_target(self, target: DiscoveredTarget) -> List[ExtractedEventCandidate]:
        """Fetch/extract raw event candidates for a single discovered target."""

    def get_seed_urls(self) -> List[str]:
        urls = list(self.source.discovery_urls or [])
        if not urls and self.source.base_url:
            urls = [self.source.base_url]
        return [u for u in urls if isinstance(u, str) and u.strip()]

    def url_is_relevant(self, url: str) -> bool:
        """Apply SSRF guard, optional same-domain rule, and include/exclude regex patterns from config_json."""
        safe, _ = is_safe_public_url(url)
        if not safe:
            return False

        if self.config.get('same_domain_only', False) and self.source.base_url:
            base_host = (urlparse(self.source.base_url).hostname or '').lower().lstrip('www.')
            target_host = (urlparse(url).hostname or '').lower().lstrip('www.')
            if base_host and target_host and target_host != base_host and not target_host.endswith('.' + base_host):
                return False

        exclude_patterns = self.config.get('url_exclude_patterns') or []
        for pattern in exclude_patterns:
            try:
                if re.search(pattern, url, re.IGNORECASE):
                    return False
            except re.error:
                continue

        include_patterns = self.config.get('url_include_patterns') or []
        if include_patterns:
            for pattern in include_patterns:
                try:
                    if re.search(pattern, url, re.IGNORECASE):
                        return True
                except re.error:
                    continue
            return False

        return True

    def discover_links_from_html(
        self,
        html: str,
        page_url: str,
        link_selector: Optional[str] = None,
        limit: int = 30,
    ) -> List[str]:
        """Extract unique, policy-compliant links from a listing page HTML document."""
        if not html:
            return []
        soup = BeautifulSoup(html, 'lxml')
        anchors = soup.select(link_selector) if link_selector else soup.find_all('a', href=True)

        seen = set()
        results: List[str] = []
        for anchor in anchors:
            href = anchor.get('href')
            if not href:
                continue
            resolved = resolve_url(page_url, href)
            if not resolved or not resolved.startswith(('http://', 'https://')):
                continue
            canonical = canonicalize_url(resolved)
            if canonical == canonicalize_url(page_url) or canonical in seen:
                continue
            if not self.url_is_relevant(canonical):
                continue
            seen.add(canonical)
            results.append(canonical)
            if len(results) >= limit:
                break
        return results

    def maybe_ai_extract(self, html: str, page_url: str) -> List[ExtractedEventCandidate]:
        """Invoke optional AI fallback ONLY when configured & deterministic extraction missed."""
        try:
            from ..ai.ai_extractor import extract_event_with_ai_fallback
        except ImportError:
            return []

        clean_text = extract_clean_visible_text(html, max_chars=7000)
        if not clean_text or len(clean_text) < 60:
            return []
        candidate = extract_event_with_ai_fallback(
            page_text=clean_text,
            page_url=page_url,
            source=self.source,
        )
        return [candidate] if candidate else []
