from typing import Any, Dict, List
from bs4 import BeautifulSoup
from lxml import etree

from ..schemas import ExtractedEventCandidate
from ..utils.date_utils import parse_event_datetime
from ..utils.url_utils import canonicalize_url, resolve_url


SAFE_XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)


def parse_sitemap_xml(xml_text: str, base_url: str) -> Dict[str, List[str]]:
    """
    Parse XML sitemap or sitemapindex safely without entity expansion.
    Returns {'sitemaps': [...], 'urls': [...]}.
    """
    sitemaps: List[str] = []
    urls: List[str] = []
    if not xml_text:
        return {'sitemaps': sitemaps, 'urls': urls}

    try:
        root = etree.fromstring(xml_text.encode('utf-8', errors='ignore'), parser=SAFE_XML_PARSER)
    except Exception:
        return {'sitemaps': sitemaps, 'urls': urls}

    if root is None:
        return {'sitemaps': sitemaps, 'urls': urls}

    for elem in root.iter():
        tag_name = _local_tag(elem.tag)
        if tag_name == 'sitemap':
            loc = _child_text(elem, 'loc')
            if loc:
                sitemaps.append(resolve_url(base_url, loc))
        elif tag_name == 'url':
            loc = _child_text(elem, 'loc')
            if loc:
                urls.append(resolve_url(base_url, loc))

    return {'sitemaps': sitemaps, 'urls': urls}


def parse_rss_or_atom_feed(xml_text: str, feed_url: str, source_name: str = '') -> List[ExtractedEventCandidate]:
    """Parse RSS 2.0 or Atom feeds into event candidates / discoverable links cleanly."""
    if not xml_text:
        return []

    try:
        root = etree.fromstring(xml_text.encode('utf-8', errors='ignore'), parser=SAFE_XML_PARSER)
    except Exception:
        return []

    if root is None:
        return []

    candidates: List[ExtractedEventCandidate] = []
    # Support RSS <item> and Atom <entry>
    for elem in root.iter():
        tag_name = _local_tag(elem.tag)
        if tag_name not in ('item', 'entry'):
            continue

        title = _child_text(elem, 'title')
        if not title or len(title) < 3:
            continue

        link = _extract_feed_link(elem, feed_url)
        if not link:
            continue

        raw_desc = _child_text(elem, 'description') or _child_text(elem, 'summary') or _child_text(elem, 'content')
        description = ' '.join(BeautifulSoup(raw_desc, 'lxml').get_text(' ', strip=True).split())

        # Event-specific RSS extensions (ev:startdate / tribe:eventDate / pubDate)
        start_raw = (
            _child_text(elem, 'startdate')
            or _child_text(elem, 'dtstart')
            or _child_text(elem, 'eventdate')
            or _child_text(elem, 'pubdate')
            or _child_text(elem, 'updated')
        )
        parsed_dt = parse_event_datetime(start_raw)
        location = _child_text(elem, 'location') or _child_text(elem, 'venue') or ''
        organizer = _child_text(elem, 'author') or _child_text(elem, 'creator') or source_name

        tags: List[str] = []
        for child in elem:
            if _local_tag(child.tag) == 'category' and (child.text or '').strip():
                tags.append(child.text.strip().lower())

        is_online = bool(location and any(k in location.lower() for k in ('online', 'virtual', 'webinar')))

        candidates.append(
            ExtractedEventCandidate(
                title=title,
                description=description,
                start_datetime_raw=start_raw,
                event_date=parsed_dt.event_date,
                event_time=parsed_dt.event_time,
                time_known=parsed_dt.time_known,
                timezone_name=parsed_dt.timezone_name,
                venue=location,
                location=location or ('Online' if is_online else ''),
                city='Online' if is_online else 'Bengaluru',
                is_online=is_online,
                organizer=organizer,
                source_name=source_name or organizer,
                source_url=link,
                registration_url=link,
                tags=tags[:10],
                external_event_id=_child_text(elem, 'guid') or _child_text(elem, 'id') or '',
                extraction_method='rss_atom',
                extraction_confidence=0.72 if parsed_dt.event_date else 0.45,
                raw_payload={'feed_url': feed_url, 'title': title, 'start_raw': start_raw},
            )
        )

    return candidates


def parse_ical_events(ics_text: str, feed_url: str, source_name: str = '') -> List[ExtractedEventCandidate]:
    """Parse standard RFC 5545 VCALENDAR/VEVENT blocks (.ics) deterministically without external deps."""
    if not ics_text or 'BEGIN:VEVENT' not in ics_text:
        return []

    # Unfold folded iCalendar lines per RFC 5545
    unfolded_lines: List[str] = []
    for raw_line in ics_text.splitlines():
        if raw_line.startswith((' ', '\t')) and unfolded_lines:
            unfolded_lines[-1] += raw_line[1:]
        else:
            unfolded_lines.append(raw_line)

    candidates: List[ExtractedEventCandidate] = []
    current: Optional[Dict[str, str]] = None

    for line in unfolded_lines:
        stripped = line.strip()
        if stripped == 'BEGIN:VEVENT':
            current = {}
        elif stripped == 'END:VEVENT' and current is not None:
            candidate = _vevent_to_candidate(current, feed_url=feed_url, source_name=source_name)
            if candidate:
                candidates.append(candidate)
            current = None
        elif current is not None and ':' in stripped:
            key_part, val = stripped.split(':', 1)
            prop_name = key_part.split(';', 1)[0].upper()
            current[prop_name] = val.replace('\\n', '\n').replace('\\,', ',').strip()

    return candidates


def _vevent_to_candidate(
    vevent: Dict[str, str],
    *,
    feed_url: str,
    source_name: str,
) -> Any:
    title = vevent.get('SUMMARY', '').strip()
    if not title or len(title) < 3:
        return None

    start_raw = vevent.get('DTSTART', '')
    end_raw = vevent.get('DTEND', '')
    parsed_start = parse_event_datetime(start_raw)
    parsed_end = parse_event_datetime(end_raw) if end_raw else None

    location = vevent.get('LOCATION', '').strip()
    event_url = resolve_url(feed_url, vevent.get('URL', '')) or canonicalize_url(feed_url)
    organizer = vevent.get('ORGANIZER', '').replace('mailto:', '').strip() or source_name
    is_online = bool(location and any(w in location.lower() for w in ('http', 'zoom', 'meet.google', 'online', 'virtual')))

    return ExtractedEventCandidate(
        title=title,
        description=vevent.get('DESCRIPTION', '').strip(),
        start_datetime_raw=start_raw,
        end_datetime_raw=end_raw,
        event_date=parsed_start.event_date,
        event_time=parsed_start.event_time,
        time_known=parsed_start.time_known,
        end_date=parsed_end.event_date if parsed_end else None,
        end_time=parsed_end.event_time if parsed_end else None,
        timezone_name=parsed_start.timezone_name,
        venue=location,
        location=location or ('Online' if is_online else 'Bengaluru'),
        city='Online' if is_online else 'Bengaluru',
        is_online=is_online,
        organizer=organizer,
        source_name=source_name or organizer,
        source_url=event_url,
        registration_url=event_url,
        external_event_id=vevent.get('UID', '')[:255],
        extraction_method='ical',
        extraction_confidence=0.90 if parsed_start.event_date else 0.65,
        raw_payload=dict(vevent),
    )


def _local_tag(tag: Any) -> str:
    if not isinstance(tag, str):
        return ''
    return tag.rsplit('}', 1)[-1].lower()


def _child_text(elem: Any, wanted_tag: str) -> str:
    wanted = wanted_tag.lower()
    for child in elem:
        if _local_tag(child.tag) == wanted and child.text:
            return ' '.join(child.text.split())
    return ''


def _extract_feed_link(elem: Any, feed_url: str) -> str:
    for child in elem:
        if _local_tag(child.tag) == 'link':
            href = (child.attrib.get('href') or '').strip()
            if href:
                return resolve_url(feed_url, href)
            if child.text and child.text.strip():
                return resolve_url(feed_url, child.text.strip())
    return ''
