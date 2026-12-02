from typing import List

from ..extractors.html_extractor import extract_single_event_from_html
from ..extractors.jsonld_extractor import extract_jsonld_events
from ..extractors.rss_extractor import parse_rss_or_atom_feed, parse_sitemap_xml
from ..schemas import ExtractedEventCandidate
from ..utils.url_utils import canonicalize_url
from .base import BaseConnector, DiscoveredTarget


class RssSitemapConnector(BaseConnector):
    """Discover and extract events from RSS/Atom feeds and XML Sitemaps cleanly."""

    def discover(self, limit: int = 20) -> List[DiscoveredTarget]:
        targets: List[DiscoveredTarget] = []
        seen = set()

        for seed_url in self.get_seed_urls():
            resp = self.http_client.get(
                seed_url,
                rate_limit_seconds=self.source.rate_limit_seconds,
                check_robots=self.source.respect_robots_txt,
            )
            body = resp.text.strip()

            # XML Sitemap / Sitemap Index
            if '<urlset' in body[:1500].lower() or '<sitemapindex' in body[:1500].lower():
                parsed_map = parse_sitemap_xml(body, resp.final_url)
                for url in parsed_map['urls']:
                    if url in seen or not self.url_is_relevant(url):
                        continue
                    seen.add(url)
                    targets.append(DiscoveredTarget(url=url, canonical_url=canonicalize_url(url), discovery_method='sitemap'))
                    if len(targets) >= limit:
                        return targets

                # Depth-1 sitemapindex traversal (bounded)
                for child_map_url in parsed_map['sitemaps'][:3]:
                    if not self.url_is_relevant(child_map_url) and not self.config.get('follow_child_sitemaps', True):
                        continue
                    try:
                        child_resp = self.http_client.get(
                            child_map_url,
                            rate_limit_seconds=self.source.rate_limit_seconds,
                            check_robots=self.source.respect_robots_txt,
                        )
                    except Exception:
                        continue
                    child_parsed = parse_sitemap_xml(child_resp.text, child_resp.final_url)
                    for url in child_parsed['urls']:
                        if url in seen or not self.url_is_relevant(url):
                            continue
                        seen.add(url)
                        targets.append(DiscoveredTarget(url=url, canonical_url=canonicalize_url(url), discovery_method='sitemap'))
                        if len(targets) >= limit:
                            return targets
                continue

            # RSS / Atom Feed
            feed_candidates = parse_rss_or_atom_feed(body, feed_url=resp.final_url, source_name=self.source.name)
            enrich_pages = bool(self.config.get('enrich_item_pages', True))
            for cand in feed_candidates:
                canonical = canonicalize_url(cand.source_url)
                if canonical in seen or not self.url_is_relevant(canonical):
                    continue
                seen.add(canonical)
                targets.append(
                    DiscoveredTarget(
                        url=cand.source_url,
                        canonical_url=canonical,
                        discovery_method='rss_atom',
                        inline_candidate=None if enrich_pages else cand,
                    )
                )
                if len(targets) >= limit:
                    return targets

        return targets[:limit]

    def extract_target(self, target: DiscoveredTarget) -> List[ExtractedEventCandidate]:
        if target.inline_candidate is not None:
            return [target.inline_candidate]

        resp = self.http_client.get(
            target.url,
            rate_limit_seconds=self.source.rate_limit_seconds,
            check_robots=self.source.respect_robots_txt,
        )

        jsonld = extract_jsonld_events(resp.text, page_url=resp.final_url, source_name=self.source.name)
        if jsonld:
            return jsonld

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
