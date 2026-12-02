from typing import List

from ..extractors.html_extractor import extract_single_event_from_html
from ..extractors.jsonld_extractor import extract_jsonld_events, extract_opengraph_metadata
from ..schemas import ExtractedEventCandidate
from ..utils.url_utils import canonicalize_url
from .base import BaseConnector, DiscoveredTarget


class StructuredDataConnector(BaseConnector):
    """
    Connector prioritizing schema.org JSON-LD + OpenGraph metadata on listing and detail pages,
    with safe generic HTML fallback when fields are missing.
    """

    def discover(self, limit: int = 15) -> List[DiscoveredTarget]:
        targets: List[DiscoveredTarget] = []
        seen = set()
        link_selector = self.config.get('link_selector') or (self.config.get('selectors') or {}).get('link_selector')

        for seed_url in self.get_seed_urls():
            resp = self.http_client.get(
                seed_url,
                rate_limit_seconds=self.source.rate_limit_seconds,
                check_robots=self.source.respect_robots_txt,
            )

            # Collect any JSON-LD events embedded directly on the listing page
            embedded = extract_jsonld_events(resp.text, page_url=resp.final_url, source_name=self.source.name)
            for candidate in embedded:
                canonical = canonicalize_url(candidate.source_url)
                if canonical in seen:
                    continue
                if self.config.get('url_include_patterns') and not self.url_is_relevant(canonical):
                    continue
                seen.add(canonical)
                targets.append(
                    DiscoveredTarget(
                        url=candidate.source_url,
                        canonical_url=canonical,
                        discovery_method='jsonld_inline',
                        inline_candidate=candidate,
                    )
                )
                if len(targets) >= limit:
                    return targets

            # Only follow HTML child links if inline JSON-LD yielded nothing or child link discovery is enabled
            should_follow_links = (not embedded) or bool(self.config.get('discover_child_links', True))
            if should_follow_links:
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

            # If listing page itself had a single event and no child links were configured
            if not targets:
                canonical_seed = canonicalize_url(resp.final_url)
                targets.append(DiscoveredTarget(url=resp.final_url, canonical_url=canonical_seed, discovery_method='direct_page'))

        return targets[:limit]

    def extract_target(self, target: DiscoveredTarget) -> List[ExtractedEventCandidate]:
        if target.inline_candidate is not None and not self.config.get('always_fetch_detail', False):
            return [target.inline_candidate]

        resp = self.http_client.get(
            target.url,
            rate_limit_seconds=self.source.rate_limit_seconds,
            check_robots=self.source.respect_robots_txt,
        )

        candidates = extract_jsonld_events(resp.text, page_url=resp.final_url, source_name=self.source.name)
        og = extract_opengraph_metadata(resp.text, page_url=resp.final_url)
        if candidates:
            # Enrich missing image/description fields from OpenGraph cleanly
            for cand in candidates:
                if not cand.image_url and og.get('image_url'):
                    cand.image_url = og['image_url']
                if not cand.description and og.get('description'):
                    cand.description = og['description']
            return candidates

        fallback = extract_single_event_from_html(
            resp.text,
            page_url=resp.final_url,
            selectors=self.config.get('selectors'),
            source_name=self.source.name,
        )
        if fallback and fallback.event_date:
            return [fallback]

        ai_candidates = self.maybe_ai_extract(resp.text, resp.final_url)
        if ai_candidates:
            return ai_candidates
        return [fallback] if fallback else []
