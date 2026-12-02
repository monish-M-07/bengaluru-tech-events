from datetime import timedelta
import hashlib
import json
import re
from typing import Optional

from django.utils import timezone

from djangoapp.models import Event, ScrapingSource
from ..schemas import ExtractedEventCandidate, NormalizedEventData
from ..utils.date_utils import IST_ZONE_NAME, parse_event_datetime
from ..utils.url_utils import canonicalize_url, url_sha256
from .classification import classify_event
from .quality_scoring import assess_event_quality


BENGALURU_AREA_PATTERNS = (
    'bengaluru', 'bangalore', 'indiranagar', 'koramangala', 'hsr layout', 'whitefield',
    'bellandur', 'electronic city', 'mg road', 'church street', 'jayanagar', 'malleshwaram',
    'hebbal', 'marathahalli', 'btm layout', 'ulsoor', 'sadashivanagar', 'jp nagar',
    'domlur', 'yelahanka', 'manyata', 'outer ring road', 'orr', 'cunningham road',
)

OTHER_CITY_PATTERNS = (
    'mumbai', 'delhi', 'new delhi', 'gurgaon', 'gurugram', 'noida', 'hyderabad',
    'chennai', 'pune', 'kolkata', 'ahmedabad', 'san francisco', 'new york', 'nyc',
    'manhattan', 'brooklyn', 'london', 'singapore', 'berlin', 'dubai', 'austin',
    'seattle', 'boston', 'chicago', 'los angeles', 'toronto', 'tokyo',
)


def normalize_title_for_fingerprint(title: str) -> str:
    cleaned = re.sub(r'[^a-z0-9\s]', ' ', (title or '').lower())
    tokens = [tok for tok in cleaned.split() if tok not in {'the', 'a', 'an', 'edition', 'bengaluru', 'bangalore'}]
    return ' '.join(tokens)


def normalize_city_and_location(
    *,
    raw_city: str,
    raw_location: str,
    raw_venue: str,
    title: str,
    description: str,
    is_online: bool,
    source_default_city: str = 'Bengaluru',
) -> tuple[str, str, bool]:
    """Normalize city names ('Bangalore' -> 'Bengaluru'), preserve venue details, and flag out-of-city events."""
    combined_loc = ' '.join(p for p in (raw_venue, raw_location, raw_city) if p).strip()
    lowered_loc = combined_loc.lower()
    lowered_all = f"{combined_loc} {title} {description[:300]}".lower()

    if any(k in lowered_loc for k in ('online', 'virtual', 'webinar', 'zoom', 'google meet', 'youtube live')):
        if not any(area in lowered_loc for area in BENGALURU_AREA_PATTERNS):
            is_online = True

    if is_online and not combined_loc:
        return 'Online', 'Online', True

    matched_other_in_loc = next((c for c in OTHER_CITY_PATTERNS if re.search(r'\b' + re.escape(c) + r'\b', lowered_loc)), '')
    matched_other_in_title = next((c for c in OTHER_CITY_PATTERNS if re.search(r'\b' + re.escape(c) + r'\b', title.lower())), '')

    if any(area in lowered_loc for area in BENGALURU_AREA_PATTERNS):
        city = 'Bengaluru'
    elif matched_other_in_loc:
        city = 'New York' if matched_other_in_loc in ('nyc', 'brooklyn', 'manhattan') else matched_other_in_loc.title()
        is_online = False
    elif matched_other_in_title:
        city = 'New York' if matched_other_in_title in ('nyc', 'brooklyn', 'manhattan') else matched_other_in_title.title()
        is_online = False
    else:
        if raw_city.strip():
            rc = raw_city.strip()
            city = 'Bengaluru' if rc.lower() in ('bangalore', 'blr') else rc
        elif any(area in lowered_all for area in BENGALURU_AREA_PATTERNS):
            city = 'Bengaluru'
        else:
            city = 'Online' if is_online else (source_default_city or 'Bengaluru')

    display_location = raw_location.strip() or raw_venue.strip() or ('Online' if is_online else city)
    display_location = re.sub(r'\bBangalore\b', 'Bengaluru', display_location, flags=re.IGNORECASE)
    if city == 'Bengaluru' and 'bengaluru' not in display_location.lower() and not is_online:
        display_location = f"{display_location}, Bengaluru"[:255]

    return city[:100], display_location[:255], is_online


def normalize_candidate(
    candidate: ExtractedEventCandidate,
    *,
    source: Optional[ScrapingSource] = None,
) -> Optional[NormalizedEventData]:
    """Convert an ExtractedEventCandidate into a fully normalized, classified, scored NormalizedEventData."""
    event_date = candidate.event_date
    event_time = candidate.event_time
    time_known = candidate.time_known
    tz_name = candidate.timezone_name or IST_ZONE_NAME

    if event_date is None and candidate.start_datetime_raw:
        parsed = parse_event_datetime(candidate.start_datetime_raw)
        event_date = parsed.event_date
        event_time = parsed.event_time
        time_known = parsed.time_known
        tz_name = parsed.timezone_name

    if event_date is None:
        return None

    source_url = canonicalize_url(candidate.source_url)
    reg_url = canonicalize_url(candidate.registration_url or source_url)
    image_url = canonicalize_url(candidate.image_url) if candidate.image_url else ''
    u_hash = url_sha256(source_url)

    default_city = source.city if source else 'Bengaluru'
    city, location, is_online = normalize_city_and_location(
        raw_city=candidate.city,
        raw_location=candidate.location,
        raw_venue=candidate.venue,
        title=candidate.title,
        description=candidate.description,
        is_online=candidate.is_online,
        source_default_city=default_city,
    )

    default_cat = source.default_category if source else Event.CATEGORY_MEETUP
    cls_res = classify_event(
        title=candidate.title,
        description=candidate.description,
        existing_tags=candidate.tags,
        default_category=default_cat,
    )

    today = timezone.localdate()
    is_expired = event_date < (today - timedelta(days=1))

    trust = source.trust_score if source else 0.75
    quality = assess_event_quality(
        title=candidate.title,
        has_date=True,
        time_known=time_known,
        is_expired=is_expired,
        location=location,
        city=city,
        is_online=is_online,
        description=candidate.description,
        source_url=source_url,
        registration_url=reg_url,
        is_tech_relevant=cls_res.is_tech_relevant,
        tech_relevance_score=cls_res.tech_relevance_score,
        extraction_confidence=candidate.extraction_confidence,
        source_trust_score=trust,
    )

    fp_basis = f"{normalize_title_for_fingerprint(candidate.title)}|{event_date.isoformat()}|{'online' if is_online else city.lower()}"
    event_fingerprint = hashlib.sha256(fp_basis.encode('utf-8')).hexdigest()

    content_snapshot = json.dumps(
        {
            'title': candidate.title,
            'date': event_date.isoformat(),
            'time': event_time.isoformat() if event_time else '',
            'location': location,
            'description': candidate.description[:500],
            'reg': reg_url,
        },
        sort_keys=True,
    )
    content_hash = hashlib.sha256(content_snapshot.encode('utf-8')).hexdigest()

    display_source = (source.name if source else candidate.source_name or candidate.organizer or 'External Source')[:150]
    display_organizer = (candidate.organizer or display_source)[:200]

    return NormalizedEventData(
        event_name=candidate.title[:200],
        date=event_date,
        time=event_time,
        time_known=time_known,
        end_date=candidate.end_date,
        end_time=candidate.end_time,
        timezone_name=tz_name,
        location=location,
        venue=candidate.venue[:255],
        city=city,
        is_online=is_online,
        source=display_source,
        organizer=display_organizer,
        original_source_url=source_url[:1000],
        registration_url=reg_url[:1000],
        url_hash=u_hash,
        image_url=image_url[:1000],
        category=cls_res.category,
        subcategory=cls_res.subcategory[:80],
        event_type=cls_res.event_type,
        tags=cls_res.tags,
        description=candidate.description[:5000],
        price=candidate.price,
        is_free=candidate.is_free,
        currency=candidate.currency[:10],
        extraction_method=candidate.extraction_method[:40],
        extraction_confidence=candidate.extraction_confidence,
        quality_score=quality.quality_score,
        quality_breakdown=quality.breakdown,
        verification_status=quality.verification_status,
        recommended_status=quality.recommended_status,
        review_reason=quality.review_reason,
        event_fingerprint=event_fingerprint,
        content_hash=content_hash,
        external_event_id=candidate.external_event_id[:255],
        raw_payload=candidate.raw_payload,
    )
