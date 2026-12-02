import os
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

from ..extractors.rss_extractor import parse_ical_events
from ..schemas import ExtractedEventCandidate
from ..utils.date_utils import parse_event_datetime
from ..utils.url_utils import canonicalize_url, resolve_url
from .base import BaseConnector, DiscoveredTarget


class ApiConnector(BaseConnector):
    """
    Config-driven JSON API & iCalendar (.ics) connector.
    Supports nested item path extraction and field mapping without custom Python subclasses per endpoint.
    """

    def _resolve_headers(self) -> Dict[str, str]:
        headers = dict(self.config.get('headers') or {})
        env_map = self.config.get('header_env_map') or {}
        for header_name, env_var in env_map.items():
            val = os.getenv(str(env_var), '').strip()
            if val:
                headers[str(header_name)] = val
        return headers

    def discover(self, limit: int = 20) -> List[DiscoveredTarget]:
        targets: List[DiscoveredTarget] = []
        headers = self._resolve_headers()
        params = self.config.get('query_params') or {}

        for seed_url in self.get_seed_urls():
            resp = self.http_client.get(
                seed_url,
                headers=headers,
                params=params,
                rate_limit_seconds=self.source.rate_limit_seconds,
                check_robots=self.source.respect_robots_txt,
            )

            # Check for iCalendar (.ics) feed first
            if 'text/calendar' in resp.content_type or 'BEGIN:VEVENT' in resp.text[:400]:
                ical_candidates = parse_ical_events(resp.text, feed_url=resp.final_url, source_name=self.source.name)
                for cand in ical_candidates[:limit]:
                    targets.append(
                        DiscoveredTarget(
                            url=cand.source_url,
                            canonical_url=canonicalize_url(cand.source_url),
                            discovery_method='ical_api',
                            inline_candidate=cand,
                        )
                    )
                continue

            try:
                data = resp.http_json if hasattr(resp, 'http_json') else __import__('json').loads(resp.text)
            except Exception as exc:
                raise ValueError(f"API response at {seed_url} is neither valid JSON nor iCalendar: {exc}") from exc

            items = self._extract_by_dot_path(data, self.config.get('items_path', ''))
            if not isinstance(items, list):
                items = [items] if isinstance(items, dict) else []

            field_map = self.config.get('field_map') or {}
            for item in items:
                if not isinstance(item, dict):
                    continue
                cand = self._map_json_item(item, base_url=resp.final_url, field_map=field_map)
                if cand is None:
                    continue
                targets.append(
                    DiscoveredTarget(
                        url=cand.source_url,
                        canonical_url=canonicalize_url(cand.source_url),
                        discovery_method='json_api',
                        inline_candidate=cand,
                    )
                )
                if len(targets) >= limit:
                    return targets

        return targets[:limit]

    def extract_target(self, target: DiscoveredTarget) -> List[ExtractedEventCandidate]:
        if target.inline_candidate is not None:
            return [target.inline_candidate]
        return []

    def _map_json_item(
        self,
        item: Dict[str, Any],
        *,
        base_url: str,
        field_map: Dict[str, str],
    ) -> Optional[ExtractedEventCandidate]:
        title = self._pick(item, field_map.get('title'), ['title', 'name', 'event_name', 'summary', 'headline'])
        if not title or len(title) < 3:
            return None

        raw_url = self._pick(item, field_map.get('url'), ['url', 'link', 'event_url', 'html_url', 'web_url'])
        slug = self._pick(item, field_map.get('slug'), ['slug'])
        template = self.config.get('detail_url_template', '')
        if not raw_url and template and slug:
            raw_url = template.format(slug=slug, id=item.get('id', ''))
        event_url = resolve_url(base_url, raw_url) if raw_url else canonicalize_url(base_url)

        reg_raw = self._pick(item, field_map.get('registration_url'), ['registration_url', 'rsvp_url', 'ticket_url'])
        reg_url = resolve_url(event_url, reg_raw) if reg_raw else event_url

        start_raw = self._pick(
            item,
            field_map.get('start_date'),
            ['start_datetime', 'start_time', 'startDate', 'start_date', 'starts_at', 'date'],
        )
        end_raw = self._pick(item, field_map.get('end_date'), ['end_datetime', 'end_time', 'endDate', 'ends_at'])
        parsed_start = parse_event_datetime(start_raw)
        parsed_end = parse_event_datetime(end_raw) if end_raw else None

        desc_raw = self._pick(item, field_map.get('description'), ['description', 'summary', 'blurb', 'body'])
        description = ' '.join(BeautifulSoup(desc_raw, 'lxml').get_text(' ', strip=True).split()) if desc_raw else ''

        venue = self._pick(item, field_map.get('venue'), ['venue.name', 'venue', 'location.name', 'place'])
        location = self._pick(item, field_map.get('location'), ['location.address', 'address', 'location', 'city']) or venue
        city = self._pick(item, field_map.get('city'), ['city', 'venue.city', 'location.city']) or self.source.city or 'Bengaluru'
        organizer = self._pick(item, field_map.get('organizer'), ['organizer.name', 'organizer', 'organization', 'host']) or self.source.name
        img_raw = self._pick(item, field_map.get('image_url'), ['image_url', 'cover_image', 'banner', 'image'])
        img_url = resolve_url(base_url, img_raw) if img_raw else ''

        is_online_val = self._extract_by_dot_path(item, field_map.get('is_online', 'is_online'))
        is_online = bool(is_online_val) if isinstance(is_online_val, bool) else bool(
            location and any(w in location.lower() for w in ('online', 'virtual', 'webinar'))
        )

        tags_val = self._extract_by_dot_path(item, field_map.get('tags', 'tags'))
        tags = [str(t).strip().lower() for t in tags_val if str(t).strip()] if isinstance(tags_val, list) else []

        ext_id = self._pick(item, field_map.get('external_id'), ['id', 'uid', 'external_id'])

        return ExtractedEventCandidate(
            title=title,
            description=description,
            start_datetime_raw=start_raw,
            end_datetime_raw=end_raw,
            event_date=parsed_start.event_date,
            event_time=parsed_start.event_time,
            time_known=parsed_start.time_known,
            end_date=parsed_end.event_date if parsed_end else None,
            end_time=parsed_end.event_time if parsed_end else None,
            timezone_name=parsed_start.timezone_name,
            venue=venue,
            location=location or ('Online' if is_online else city),
            city='Online' if is_online else city,
            is_online=is_online,
            organizer=organizer,
            source_name=self.source.name,
            source_url=event_url,
            registration_url=reg_url,
            image_url=img_url,
            tags=tags[:12],
            external_event_id=ext_id[:255],
            extraction_method='api',
            extraction_confidence=0.90 if parsed_start.event_date else 0.70,
            raw_payload=item,
        )

    def _pick(self, item: Dict[str, Any], configured_path: Optional[str], fallbacks: List[str]) -> str:
        paths = ([configured_path] if configured_path else []) + fallbacks
        for path in paths:
            val = self._extract_by_dot_path(item, path)
            if isinstance(val, (str, int, float)) and str(val).strip():
                return str(val).strip()
        return ''

    def _extract_by_dot_path(self, data: Any, path: str) -> Any:
        if not path:
            return data
        cur = data
        for part in str(path).split('.'):
            if isinstance(cur, dict):
                cur = cur.get(part)
            elif isinstance(cur, list) and part.isdigit():
                idx = int(part)
                cur = cur[idx] if 0 <= idx < len(cur) else None
            else:
                return None
            if cur is None:
                return None
        return cur
