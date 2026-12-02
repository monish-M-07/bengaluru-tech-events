import re
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup, Tag

from ..schemas import ExtractedEventCandidate
from ..utils.date_utils import parse_event_datetime
from ..utils.url_utils import canonicalize_url, resolve_url
from .jsonld_extractor import extract_opengraph_metadata


REGISTRATION_KEYWORDS = re.compile(r'\b(register|rsvp|book|tickets?|attend|join|apply|sign up)\b', re.I)


def extract_events_from_html_cards(
    html: str,
    page_url: str,
    selectors: Dict[str, Any],
    source_name: str = '',
) -> List[ExtractedEventCandidate]:
    """
    Config-driven extraction of multiple event items from a listing HTML page using CSS selectors.
    Allows supporting many sources through JSON selector configuration alone.
    """
    if not html or not selectors or not selectors.get('card_selector'):
        return []

    soup = BeautifulSoup(html, 'lxml')
    cards = soup.select(selectors['card_selector'])
    candidates: List[ExtractedEventCandidate] = []

    for card in cards:
        title = _select_text(card, selectors.get('title_selector'))
        if not title or len(title) < 3:
            continue

        href = _select_attr(card, selectors.get('url_selector') or 'a', 'href')
        event_url = resolve_url(page_url, href) if href else canonicalize_url(page_url)

        date_raw = _select_text(card, selectors.get('date_selector'))
        time_raw = _select_text(card, selectors.get('time_selector'))
        dt_attr = _select_attr(card, selectors.get('date_selector'), 'datetime')
        combined_dt = dt_attr or ' '.join(p for p in (date_raw, time_raw) if p).strip()
        parsed_dt = parse_event_datetime(combined_dt)

        venue = _select_text(card, selectors.get('venue_selector'))
        location = _select_text(card, selectors.get('location_selector')) or venue
        description = _select_text(card, selectors.get('description_selector'))
        organizer = _select_text(card, selectors.get('organizer_selector')) or source_name
        reg_href = _select_attr(card, selectors.get('registration_selector'), 'href')
        reg_url = resolve_url(event_url, reg_href) if reg_href else event_url
        img_src = _select_attr(card, selectors.get('image_selector') or 'img', 'src')
        img_url = resolve_url(page_url, img_src) if img_src else ''

        is_online = bool(location and any(w in location.lower() for w in ('online', 'virtual', 'webinar', 'zoom')))

        candidates.append(
            ExtractedEventCandidate(
                title=title,
                description=description,
                start_datetime_raw=combined_dt,
                event_date=parsed_dt.event_date,
                event_time=parsed_dt.event_time,
                time_known=parsed_dt.time_known,
                timezone_name=parsed_dt.timezone_name,
                venue=venue or location,
                location=location or ('Online' if is_online else 'Bengaluru'),
                city='Online' if is_online else 'Bengaluru',
                is_online=is_online,
                organizer=organizer,
                source_name=source_name or organizer,
                source_url=event_url,
                registration_url=reg_url,
                image_url=img_url,
                extraction_method='html_selector',
                extraction_confidence=0.80 if parsed_dt.event_date else 0.55,
                raw_payload={'card_text': ' '.join(card.get_text(' ', strip=True).split())[:1000]},
            )
        )

    return candidates


def extract_single_event_from_html(
    html: str,
    page_url: str,
    selectors: Optional[Dict[str, Any]] = None,
    source_name: str = '',
) -> Optional[ExtractedEventCandidate]:
    """Extract an event from an event detail HTML page via configured selectors and generic semantic HTML."""
    if not html:
        return None

    soup = BeautifulSoup(html, 'lxml')
    og = extract_opengraph_metadata(html, page_url)
    sel = selectors or {}

    title = (
        _select_text(soup, sel.get('title_selector'))
        or _first_heading_text(soup)
        or og.get('title', '')
    )
    if not title or len(title) < 3:
        return None

    dt_raw = (
        _select_attr(soup, sel.get('date_selector'), 'datetime')
        or _select_text(soup, sel.get('date_selector'))
        or _find_time_element_text(soup)
        or og.get('start_time', '')
    )
    time_part = _select_text(soup, sel.get('time_selector'))
    combined_dt = ' '.join(p for p in (dt_raw, time_part) if p).strip()
    parsed_dt = parse_event_datetime(combined_dt)

    venue = _select_text(soup, sel.get('venue_selector'))
    location = (
        _select_text(soup, sel.get('location_selector'))
        or venue
        or og.get('location', '')
        or _guess_bengaluru_location(soup.get_text(' ', strip=True))
    )
    description = _select_text(soup, sel.get('description_selector')) or og.get('description', '')
    organizer = _select_text(soup, sel.get('organizer_selector')) or source_name

    reg_href = _select_attr(soup, sel.get('registration_selector'), 'href') or _find_registration_link(soup, page_url)
    reg_url = resolve_url(page_url, reg_href) if reg_href else canonicalize_url(page_url)
    img_url = (
        resolve_url(page_url, _select_attr(soup, sel.get('image_selector'), 'src'))
        if sel.get('image_selector')
        else og.get('image_url', '')
    )

    is_online = bool(location and any(w in location.lower() for w in ('online', 'virtual', 'webinar', 'zoom')))

    return ExtractedEventCandidate(
        title=title,
        description=description,
        start_datetime_raw=combined_dt,
        event_date=parsed_dt.event_date,
        event_time=parsed_dt.event_time,
        time_known=parsed_dt.time_known,
        timezone_name=parsed_dt.timezone_name,
        venue=venue,
        location=location or ('Online' if is_online else ''),
        city='Online' if is_online else ('Bengaluru' if location else ''),
        is_online=is_online,
        organizer=organizer,
        source_name=source_name or organizer,
        source_url=og.get('canonical_url') or canonicalize_url(page_url),
        registration_url=reg_url,
        image_url=img_url,
        extraction_method='html_selector' if sel else 'html_generic',
        extraction_confidence=0.72 if parsed_dt.event_date else 0.45,
        raw_payload={'og': og, 'page_url': page_url},
    )


def extract_clean_visible_text(html: str, max_chars: int = 8000) -> str:
    """Strip scripts/styles/navigation boilerplate to yield bounded clean text for analysis or AI fallback."""
    if not html:
        return ''
    soup = BeautifulSoup(html, 'lxml')
    for noisy in soup(['script', 'style', 'noscript', 'svg', 'footer', 'nav']):
        noisy.decompose()
    text = ' '.join(soup.get_text(' ', strip=True).split())
    return text[:max_chars]


def _select_text(root: Any, css_selector: Optional[str]) -> str:
    if not css_selector:
        return ''
    try:
        el = root.select_one(css_selector)
    except Exception:
        return ''
    if not isinstance(el, Tag):
        return ''
    return ' '.join(el.get_text(' ', strip=True).split())


def _select_attr(root: Any, css_selector: Optional[str], attr_name: str) -> str:
    if not css_selector:
        return ''
    try:
        el = root.select_one(css_selector)
    except Exception:
        return ''
    if not isinstance(el, Tag):
        return ''
    val = el.get(attr_name)
    return str(val).strip() if val else ''


def _first_heading_text(soup: BeautifulSoup) -> str:
    h1 = soup.find('h1')
    if h1:
        return ' '.join(h1.get_text(' ', strip=True).split())
    return ''


def _find_time_element_text(soup: BeautifulSoup) -> str:
    time_tag = soup.find('time')
    if time_tag:
        return str(time_tag.get('datetime') or time_tag.get_text(' ', strip=True)).strip()
    return ''


def _find_registration_link(soup: BeautifulSoup, page_url: str) -> str:
    for anchor in soup.find_all('a', href=True):
        label = ' '.join(anchor.get_text(' ', strip=True).split())
        if label and REGISTRATION_KEYWORDS.search(label):
            resolved = resolve_url(page_url, anchor['href'])
            if resolved.startswith('http'):
                return resolved
    return ''


def _guess_bengaluru_location(text: str) -> str:
    if not text:
        return ''
    area_match = re.search(
        r'\b(Indiranagar|Koramangala|HSR Layout|Whitefield|Bellandur|Electronic City|MG Road|Church Street|Jayanagar|Malleshwaram|Hebbal|Marathahalli|Bengaluru|Bangalore)\b[^.;\n]{0,60}',
        text,
        re.IGNORECASE,
    )
    if area_match:
        return ' '.join(area_match.group(0).split()).strip(' ,.-')
    return ''
