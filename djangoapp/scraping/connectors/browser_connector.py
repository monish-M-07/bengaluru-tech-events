import logging
from typing import List

from django.conf import settings

from ..extractors.html_extractor import extract_events_from_html_cards, extract_single_event_from_html
from ..extractors.jsonld_extractor import extract_jsonld_events
from ..schemas import ExtractedEventCandidate
from ..utils.url_utils import canonicalize_url
from .base import BaseConnector, DiscoveredTarget
from .structured_data_connector import StructuredDataConnector


logger = logging.getLogger('djangoapp.scraping')


class BrowserConnector(BaseConnector):
    """
    Optional Playwright headless browser connector for JS-rendered pages.
    Degrades cleanly to static HTTP + structured extraction if Playwright is disabled or unavailable.
    """

    def _is_playwright_ready(self) -> bool:
        cfg = getattr(settings, 'SCRAPING_SETTINGS', {})
        if not cfg.get('PLAYWRIGHT_ENABLED', False) and not self.source.requires_browser:
            return False
        try:
            import playwright.sync_api  # noqa: F401
            return True
        except ImportError:
            return False

    def _render_html(self, url: str) -> str:
        if not self.http_client.can_fetch(url, check_robots=self.source.respect_robots_txt):
            raise PermissionError(f"Blocked by SSRF/robots policy: {url}")

        from playwright.sync_api import sync_playwright

        cfg = getattr(settings, 'SCRAPING_SETTINGS', {})
        timeout_ms = int(cfg.get('PLAYWRIGHT_TIMEOUT_MS', 20000))
        wait_selector = self.config.get('wait_for_selector')

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(user_agent=self.http_client.user_agent)
            try:
                page = context.new_page()
                page.goto(url, wait_until='domcontentloaded', timeout=timeout_ms)
                if wait_selector:
                    page.wait_for_selector(wait_selector, timeout=min(timeout_ms, 8000))
                else:
                    page.wait_for_timeout(1200)
                return page.content()
            finally:
                context.close()
                browser.close()

    def discover(self, limit: int = 15) -> List[DiscoveredTarget]:
        if not self._is_playwright_ready():
            logger.info("Playwright unavailable or disabled for '%s'; using structured HTML discovery.", self.source.slug)
            return StructuredDataConnector(self.source, self.http_client).discover(limit=limit)

        targets: List[DiscoveredTarget] = []
        seen = set()
        selectors = self.config.get('selectors') or {}
        link_selector = self.config.get('link_selector') or selectors.get('link_selector')

        for seed_url in self.get_seed_urls():
            html = self._render_html(seed_url)
            for cand in extract_jsonld_events(html, page_url=seed_url, source_name=self.source.name):
                canonical = canonicalize_url(cand.source_url)
                if canonical not in seen:
                    seen.add(canonical)
                    targets.append(DiscoveredTarget(url=cand.source_url, canonical_url=canonical, discovery_method='playwright_jsonld', inline_candidate=cand))
                    if len(targets) >= limit:
                        return targets

            if selectors.get('card_selector'):
                for cand in extract_events_from_html_cards(html, page_url=seed_url, selectors=selectors, source_name=self.source.name):
                    canonical = canonicalize_url(cand.source_url)
                    if canonical not in seen:
                        seen.add(canonical)
                        targets.append(DiscoveredTarget(url=cand.source_url, canonical_url=canonical, discovery_method='playwright_cards', inline_candidate=cand))
                        if len(targets) >= limit:
                            return targets

            for link in self.discover_links_from_html(html, page_url=seed_url, link_selector=link_selector, limit=limit - len(targets)):
                if link not in seen:
                    seen.add(link)
                    targets.append(DiscoveredTarget(url=link, canonical_url=link, discovery_method='playwright_link'))
                    if len(targets) >= limit:
                        return targets
        return targets[:limit]

    def extract_target(self, target: DiscoveredTarget) -> List[ExtractedEventCandidate]:
        if target.inline_candidate is not None:
            return [target.inline_candidate]

        if not self._is_playwright_ready():
            return StructuredDataConnector(self.source, self.http_client).extract_target(target)

        html = self._render_html(target.url)
        jsonld = extract_jsonld_events(html, page_url=target.url, source_name=self.source.name)
        if jsonld:
            return jsonld

        candidate = extract_single_event_from_html(
            html,
            page_url=target.url,
            selectors=self.config.get('selectors'),
            source_name=self.source.name,
        )
        if candidate and candidate.event_date:
            return [candidate]
        ai_candidates = self.maybe_ai_extract(html, target.url)
        return ai_candidates if ai_candidates else ([candidate] if candidate else [])
