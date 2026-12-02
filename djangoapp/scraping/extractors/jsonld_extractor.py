import json
import re
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

from ..schemas import ExtractedEventCandidate
from ..utils.date_utils import parse_event_datetime
from ..utils.url_utils import canonicalize_url, resolve_url


EVENT_SCHEMA_TYPES = {
    'event',
    'socialevent',
    'educationevent',
    'businessevent',
    'Hackathon'.lower(),
    'publicationevent',
    'screeningevent',
    'visualartsevent',
    'musicevent',
    'festivalevent',
}


def extract_jsonld_events(html: str, page_url: str, source_name: str = '') -> List[ExtractedEventCandidate]:
    """Extract schema.org Event objects embedded in HTML <script type='application/ld+json'> blocks."""
    if not html:
        return []

    soup = BeautifulSoup(html, 'lxml')
    scripts = soup.find_all('script', attrs={'type': re.compile(r'application/ld\+json', re.I)})
    candidates: List[ExtractedEventCandidate] = []

    for script in scripts:
        raw_text = (script.string or script.get_text() or '').strip()
        if not raw_text:
            continue
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError:
            continue

        for node in _iter_event_nodes(payload):
            candidate = _node_to_candidate(node, page_url=page_url, source_name=source_name)
            if candidate is not None:
                candidates.append(candidate)

    return candidates


def extract_opengraph_metadata(html: str, page_url: str) -> Dict[str, str]:
    """Extract OpenGraph, standard HTML title/meta description, and canonical URL hints."""
    if not html:
        return {}
    soup = BeautifulSoup(html, 'lxml')
    meta: Dict[str, str] = {}

    canonical_link = soup.find('link', attrs={'rel': lambda r: r and 'canonical' in r})
    if canonical_link and canonical_link.get('href'):
        meta['canonical_url'] = resolve_url(page_url, canonical_link['href'])

    for tag in soup.find_all('meta'):
        prop = (tag.get('property') or tag.get('name') or '').strip().lower()
        content = (tag.get('content') or '').strip()
        if not prop or not content:
            continue
        if prop in {'og:title', 'twitter:title'} and 'title' not in meta:
            meta['title'] = content
        elif prop in {'og:description', 'description', 'twitter:description'} and 'description' not in meta:
            meta['description'] = content
        elif prop in {'og:image', 'twitter:image'} and 'image_url' not in meta:
            meta['image_url'] = resolve_url(page_url, content)
        elif prop in {'og:url'} and 'url' not in meta:
            meta['url'] = resolve_url(page_url, content)
        elif prop in {'event:start_time', 'article:published_time'} and 'start_time' not in meta:
            meta['start_time'] = content
        elif prop in {'event:location'} and 'location' not in meta:
            meta['location'] = content

    if 'title' not in meta and soup.title and soup.title.string:
        meta['title'] = ' '.join(soup.title.string.split())

    return meta


def _iter_event_nodes(data: Any) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    if isinstance(data, list):
        for item in data:
            found.extend(_iter_event_nodes(item))
    elif isinstance(data, dict):
        schema_type = data.get('@type')
        if _is_event_type(schema_type):
            found.append(data)
        if '@graph' in data:
            found.extend(_iter_event_nodes(data['@graph']))
        for key in ('mainEntity', 'subEvent', 'events', 'itemListElement'):
            if key in data:
                found.extend(_iter_event_nodes(data[key]))
        if schema_type == 'ListItem' and isinstance(data.get('item'), dict):
            found.extend(_iter_event_nodes(data['item']))
    return found


def _is_event_type(schema_type: Any) -> bool:
    if isinstance(schema_type, list):
        return any(_is_event_type(t) for t in schema_type)
    if not isinstance(schema_type, str):
        return False
    normalized = schema_type.strip().split('/')[-1].lower()
    return normalized in EVENT_SCHEMA_TYPES or normalized.endswith('event')


def _node_to_candidate(
    node: Dict[str, Any],
    *,
    page_url: str,
    source_name: str,
) -> Optional[ExtractedEventCandidate]:
    title = _clean_text(node.get('name') or node.get('headline'))
    if not title or len(title) < 3:
        return None

    start_raw = str(node.get('startDate') or '').strip()
    end_raw = str(node.get('endDate') or '').strip()
    parsed_start = parse_event_datetime(start_raw)
    parsed_end = parse_event_datetime(end_raw) if end_raw else None

    venue, location, city, is_online = _parse_location(node)
    attendance_mode = str(node.get('eventAttendanceMode') or '').lower()
    if 'online' in attendance_mode:
        is_online = True
    elif 'mixed' in attendance_mode and not venue:
        is_online = False

    event_url = resolve_url(page_url, str(node.get('url') or page_url)) or canonicalize_url(page_url)
    organizer_name = _parse_organizer(node.get('organizer'))
    image_url = _parse_image(node.get('image'), page_url)
    price, is_free, currency, offer_url = _parse_offers(node.get('offers'), page_url, node.get('isAccessibleForFree'))

    keywords_raw = node.get('keywords')
    tags: List[str] = []
    if isinstance(keywords_raw, list):
        tags = [str(k).strip().lower() for k in keywords_raw if str(k).strip()]
    elif isinstance(keywords_raw, str):
        tags = [k.strip().lower() for k in keywords_raw.split(',') if k.strip()]

    return ExtractedEventCandidate(
        title=title,
        description=_clean_text(node.get('description')),
        start_datetime_raw=start_raw,
        end_datetime_raw=end_raw,
        event_date=parsed_start.event_date,
        event_time=parsed_start.event_time,
        time_known=parsed_start.time_known,
        end_date=parsed_end.event_date if parsed_end else None,
        end_time=parsed_end.event_time if parsed_end else None,
        timezone_name=parsed_start.timezone_name,
        venue=venue,
        location=location or venue or ('Online' if is_online else ''),
        city=city or ('Online' if is_online else 'Bengaluru'),
        is_online=is_online,
        organizer=organizer_name,
        source_name=source_name or organizer_name,
        source_url=event_url,
        registration_url=offer_url or event_url,
        image_url=image_url,
        price=price,
        is_free=is_free,
        currency=currency or 'INR',
        tags=tags[:12],
        external_event_id=str(node.get('@id') or node.get('identifier') or '')[:255],
        extraction_method='json_ld',
        extraction_confidence=0.92 if parsed_start.event_date else 0.72,
        raw_payload=node,
    )


def _clean_text(val: Any) -> str:
    if not val:
        return ''
    text = BeautifulSoup(str(val), 'lxml').get_text(' ', strip=True)
    return ' '.join(text.split())


def _parse_location(node: Dict[str, Any]):
    loc = node.get('location')
    venue = ''
    location_parts: List[str] = []
    city = ''
    is_online = False

    if isinstance(loc, list) and loc:
        # Prefer physical Place over VirtualLocation for Bengaluru events when hybrid
        physical = [item for item in loc if isinstance(item, dict) and item.get('@type') != 'VirtualLocation']
        virtual = [item for item in loc if isinstance(item, dict) and item.get('@type') == 'VirtualLocation']
        loc = physical[0] if physical else (virtual[0] if virtual else loc[0])

    if isinstance(loc, str):
        venue = loc.strip()
        location_parts.append(venue)
    elif isinstance(loc, dict):
        loc_type = str(loc.get('@type') or '').lower()
        if 'virtuallocation' in loc_type:
            is_online = True
            venue = _clean_text(loc.get('name') or 'Online')
            location_parts.append(venue)
        else:
            venue = _clean_text(loc.get('name'))
            if venue:
                location_parts.append(venue)
            addr = loc.get('address')
            if isinstance(addr, str) and addr.strip():
                location_parts.append(addr.strip())
            elif isinstance(addr, dict):
                street = _clean_text(addr.get('streetAddress'))
                locality = _clean_text(addr.get('addressLocality'))
                region = _clean_text(addr.get('addressRegion'))
                if street:
                    location_parts.append(street)
                if locality:
                    location_parts.append(locality)
                    city = locality
                elif region:
                    city = region

    combined = ', '.join(dict.fromkeys([p for p in location_parts if p]))
    if not is_online and combined and any(tok in combined.lower() for tok in ('online', 'zoom', 'google meet', 'virtual', 'webinar')):
        if 'bengaluru' not in combined.lower() and 'bangalore' not in combined.lower():
            is_online = True
    return venue, combined, city, is_online


def _parse_organizer(org: Any) -> str:
    if isinstance(org, list) and org:
        org = org[0]
    if isinstance(org, str):
        return org.strip()
    if isinstance(org, dict):
        return _clean_text(org.get('name'))
    return ''


def _parse_image(img: Any, page_url: str) -> str:
    if isinstance(img, list) and img:
        img = img[0]
    if isinstance(img, dict):
        img = img.get('url') or img.get('contentUrl') or ''
    if isinstance(img, str) and img.strip():
        return resolve_url(page_url, img.strip())
    return ''


def _parse_offers(offers: Any, page_url: str, accessible_free: Any):
    is_free = bool(accessible_free) if accessible_free is not None else None
    price = None
    currency = 'INR'
    offer_url = ''

    if isinstance(offers, list) and offers:
        offers = offers[0]
    if isinstance(offers, dict):
        if offers.get('url'):
            offer_url = resolve_url(page_url, str(offers['url']))
        if offers.get('priceCurrency'):
            currency = str(offers['priceCurrency']).strip().upper()[:10]
        raw_price = offers.get('price')
        if raw_price is not None and str(raw_price).strip() != '':
            try:
                num = float(str(raw_price).strip())
                price = round(num, 2)
                if num == 0:
                    is_free = True
                else:
                    is_free = False
            except ValueError:
                pass
    return price, is_free, currency, offer_url
