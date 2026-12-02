from typing import List

from ..extractors.html_extractor import extract_events_from_html_cards, extract_single_event_from_html
from ..extractors.jsonld_extractor import extract_jsonld_events
from ..schemas import ExtractedEventCandidate
from ..utils.url_utils import canonicalize_url
from .base import BaseConnector, DiscoveredTarget


class HtmlSelectorConnector(BaseConnector):
    """
    Config-driven HTML connector supporting both multi-card event listing pages and
    detail-page scraping via declarative CSS selectors stored in ScrapingSource.config_json.
    """

    def discover(self, limit: int = 15) -> List[DiscoveredTarget]:
        targets: List[DiscoveredTarget] = []
        seen = set()
        selectors = self.config.get('selectors') or {}
        link_selector = self.config.get('link_selector') or selectors.get('link_selector')

        for seed_url in self.get_seed_urls():
            resp = self.http_client.get(
                seed_url,
                rate_limit_seconds=self.source.rate_limit_seconds,
                check_robots=self.source.respect_robots_txt,
            )

            # Card-based listing extraction when card_selector is configured
            if selectors.get('card_selector'):
                card_candidates = extract_events_from_html_cards(
                    resp.text,
                    page_url=resp.final_url,
                    selectors=selectors,
                    source_name=self.source.name,
                )
                for idx, cand in enumerate(card_candidates):
                    key = f"{canonicalize_url(cand.source_url)}#{cand.title.lower()[:40]}"
                    if key in seen:
                        continue
                    seen.add(key)
                    targets.append(
                        DiscoveredTarget(
                            url=cand.source_url,
                            canonical_url=canonicalize_url(cand.source_url),
                            discovery_method='html_card',
                            inline_candidate=cand,
                        )
                    )
                    if len(targets) >= limit:
                        return targets

            # Detail-link discovery fallback or augmentation
            if link_selector or not targets:
                links = self.discover_links_from_html(
                    resp.text,
                    page_url=resp.final_url,
                    link_selector=link_selector,
                    limit=max(limit - len(targets), 1),
                )
                for link in links:
                    if link in seen:
                        continue
                    seen.add(link)
                    targets.append(
                        DiscoveredTarget(
                            url=link,
                            canonical_url=link,
                            discovery_method='html_link',
                        )
                    )
                    if len(targets) >= limit:
                        return targets

        return targets[:limit]

    def extract_target(self, target: DiscoveredTarget) -> List[ExtractedEventCandidate]:
        if target.inline_candidate is not None and target.inline_candidate.event_date:
            return [target.inline_candidate]

        resp = self.http_client.get(
            target.url,
            rate_limit_seconds=self.source.rate_limit_seconds,
            check_robots=self.source.respect_robots_txt,
        )

        # Always prefer JSON-LD if detail page provides structured schema.org data
        jsonld_candidates = extract_jsonld_events(resp.text, page_url=resp.final_url, source_name=self.source.name)
        if jsonld_candidates:
            return jsonld_candidates

        selectors = self.config.get('detail_selectors') or self.config.get('selectors') or {}
        candidate = extract_single_event_from_html(
            resp.text,
            page_url=resp.final_url,
            selectors=selectors,
            source_name=self.source.name,
        )
        if candidate and candidate.event_date:
            return [candidate]

        ai_candidates = self.maybe_ai_extract(resp.text, resp.final_url)
        if ai_candidates:
            return ai_candidates
        return [candidate] if candidate else []
