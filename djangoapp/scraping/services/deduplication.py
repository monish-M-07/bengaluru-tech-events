from dataclasses import dataclass
from datetime import timedelta
from typing import Any, List, Optional, Tuple

from django.db import transaction
from django.utils import timezone
from rapidfuzz import fuzz

from djangoapp.models import Event, EventReview, ScrapingRun, ScrapingSource, SourceEvent
from ..schemas import NormalizedEventData


# Fields a scraper may populate or update unless locked in manually_edited_fields
SCRAPER_MANAGED_FIELDS = (
    'event_name',
    'date',
    'time',
    'time_known',
    'end_date',
    'end_time',
    'timezone_name',
    'location',
    'venue',
    'city',
    'is_online',
    'source',
    'organizer',
    'original_source_url',
    'registration_url',
    'url_hash',
    'image_url',
    'category',
    'subcategory',
    'event_type',
    'tags',
    'description',
    'price',
    'is_free',
    'currency',
)

# Subset of enrichment fields safe to fill when empty on purely manual events
EMPTY_ENRICHMENT_FIELDS = (
    'description',
    'original_source_url',
    'registration_url',
    'image_url',
    'organizer',
    'venue',
    'subcategory',
    'tags',
    'end_date',
    'end_time',
)


@dataclass
class DeduplicationDecision:
    action: str  # 'created' | 'updated' | 'skipped' | 'flagged_duplicate'
    event: Optional[Event]
    match_stage: str
    similarity_score: float = 1.0


def find_duplicate_match(item: NormalizedEventData) -> Tuple[Optional[Event], str, float, Optional[Event]]:
    """
    Multi-stage deduplication across existing canonical Event rows:
      Stage 1: Exact URL hash (Event.url_hash or SourceEvent.url_hash)
      Stage 2: Exact registration URL match
      Stage 3: Exact fingerprint (normalized_title + date + city)
      Stage 4: Fuzzy title similarity within +/- 1 day window
    Returns: (auto_merge_target, stage_name, score, possible_duplicate_candidate)
    """
    # Stage 1: Canonical Source URL match
    existing_se = SourceEvent.objects.select_related('event').filter(url_hash=item.url_hash).first()
    if existing_se:
        return existing_se.event, 'source_event_url', 1.0, None

    by_url = Event.objects.filter(url_hash=item.url_hash).first()
    if by_url:
        return by_url, 'event_url_hash', 1.0, None

    # Stage 2: Exact registration URL match
    if item.registration_url:
        by_reg = Event.objects.filter(registration_url=item.registration_url).first()
        if by_reg:
            return by_reg, 'registration_url', 0.99, None

    # Stage 3: Exact normalized fingerprint match
    by_fp = Event.objects.filter(event_fingerprint=item.event_fingerprint).first()
    if by_fp:
        return by_fp, 'exact_fingerprint', 0.98, None

    # Stage 4: Fuzzy match on events within +/- 1 day
    window_start = item.date - timedelta(days=1)
    window_end = item.date + timedelta(days=1)
    candidates = Event.objects.filter(date__gte=window_start, date__lte=window_end)

    best_score = 0.0
    best_event: Optional[Event] = None
    for cand in candidates:
        score = fuzz.token_set_ratio(item.event_name.lower(), cand.event_name.lower()) / 100.0
        # Require exact same calendar date if venue doesn't strongly reinforce
        if cand.date != item.date:
            score -= 0.05
        if score > best_score:
            best_score = score
            best_event = cand

    if best_event is not None:
        if best_score >= 0.90:
            return best_event, 'fuzzy_title_date', round(best_score, 3), None
        if best_score >= 0.78:
            return None, 'possible_duplicate_borderline', round(best_score, 3), best_event

    return None, 'none', 0.0, None


@transaction.atomic
def persist_normalized_event(
    item: NormalizedEventData,
    *,
    source: ScrapingSource,
    run: Optional[ScrapingRun] = None,
    dry_run: bool = False,
) -> DeduplicationDecision:
    """Persist a validated, normalized event with full deduplication, manual-edit lock respect, and provenance."""
    matched, stage, score, borderline = find_duplicate_match(item)

    if dry_run:
        if matched is not None:
            return DeduplicationDecision(action='updated', event=matched, match_stage=stage, similarity_score=score)
        return DeduplicationDecision(action='created', event=None, match_stage=stage, similarity_score=score)

    now = timezone.now()

    if matched is None:
        created_event = Event.objects.create(
            event_name=item.event_name,
            date=item.date,
            time=item.time,
            time_known=item.time_known,
            end_date=item.end_date,
            end_time=item.end_time,
            timezone_name=item.timezone_name,
            location=item.location,
            venue=item.venue,
            city=item.city,
            is_online=item.is_online,
            source=item.source,
            organizer=item.organizer,
            original_source_url=item.original_source_url,
            registration_url=item.registration_url,
            url_hash=item.url_hash,
            image_url=item.image_url,
            category=item.category,
            subcategory=item.subcategory,
            event_type=item.event_type,
            tags=item.tags,
            description=item.description,
            price=item.price,
            is_free=item.is_free,
            currency=item.currency,
            event_origin=Event.ORIGIN_SCRAPED,
            status=item.recommended_status,
            verification_status=item.verification_status,
            quality_score=item.quality_score,
            extraction_method=item.extraction_method,
            extraction_confidence=item.extraction_confidence,
            event_fingerprint=item.event_fingerprint,
            manually_edited_fields=[],
            primary_source=source,
            first_seen_at=now,
            last_seen_at=now,
            last_updated_from_source=now,
        )

        _upsert_source_event(created_event, item, source=source, run=run)
        _create_review_if_needed(created_event, item=item, source=source, borderline=borderline, similarity=score)
        return DeduplicationDecision(
            action='created',
            event=created_event,
            match_stage=stage if borderline else 'new_event',
            similarity_score=score,
        )

    # Existing event found -> merge carefully while preserving manual edits
    updated_any = _merge_into_existing_event(matched, item=item, source=source, now=now)
    _upsert_source_event(matched, item, source=source, run=run)

    return DeduplicationDecision(
        action='updated' if updated_any else 'skipped',
        event=matched,
        match_stage=stage,
        similarity_score=score,
    )


def _merge_into_existing_event(
    event: Event,
    *,
    item: NormalizedEventData,
    source: ScrapingSource,
    now: Any,
) -> bool:
    locked_fields = set(event.manually_edited_fields or [])
    changed = False

    if event.event_origin == Event.ORIGIN_MANUAL:
        # Never overwrite curator values on manually created events; only enrich empty metadata fields
        for field in EMPTY_ENRICHMENT_FIELDS:
            if field in locked_fields:
                continue
            current_val = getattr(event, field)
            new_val = getattr(item, field)
            if (current_val in (None, '', [])) and new_val not in (None, '', []):
                setattr(event, field, new_val)
                changed = True
    else:
        existing_trust = event.primary_source.trust_score if event.primary_source else 0.7
        allow_override = source.trust_score >= existing_trust

        for field in SCRAPER_MANAGED_FIELDS:
            if field in locked_fields:
                continue
            current_val = getattr(event, field)
            new_val = getattr(item, field)
            if new_val in (None, '', []):
                continue
            if current_val in (None, '', []):
                setattr(event, field, new_val)
                changed = True
            elif allow_override and current_val != new_val:
                # Special rule: never replace a known exact time with None
                if field == 'time' and not item.time_known and event.time_known:
                    continue
                setattr(event, field, new_val)
                changed = True

    # Always refresh observation timestamps and improve quality metadata if higher
    event.last_seen_at = now
    if changed:
        event.last_updated_from_source = now
    if item.quality_score > (event.quality_score or 0.0):
        event.quality_score = item.quality_score
        if event.verification_status == Event.VERIFICATION_UNVERIFIED and item.verification_status == Event.VERIFICATION_VERIFIED:
            event.verification_status = Event.VERIFICATION_VERIFIED
    if not event.event_fingerprint:
        event.event_fingerprint = item.event_fingerprint
    if not event.url_hash:
        event.url_hash = item.url_hash
    if event.primary_source is None:
        event.primary_source = source

    event.save()
    return changed


def _upsert_source_event(
    event: Event,
    item: NormalizedEventData,
    *,
    source: ScrapingSource,
    run: Optional[ScrapingRun],
) -> None:
    SourceEvent.objects.update_or_create(
        source=source,
        url_hash=item.url_hash,
        defaults={
            'event': event,
            'last_run': run,
            'source_url': item.original_source_url,
            'external_event_id': item.external_event_id,
            'extraction_method': item.extraction_method,
            'raw_payload': item.raw_payload,
            'normalized_payload': item.model_dump(mode='json', exclude={'raw_payload'}),
            'content_hash': item.content_hash,
            'quality_score': item.quality_score,
        },
    )


def _create_review_if_needed(
    event: Event,
    *,
    item: NormalizedEventData,
    source: ScrapingSource,
    borderline: Optional[Event],
    similarity: float,
) -> None:
    if item.review_reason:
        EventReview.objects.create(
            event=event,
            source=source,
            review_type=item.review_reason,
            status=EventReview.STATUS_PENDING,
            details={
                'quality_score': item.quality_score,
                'quality_breakdown': item.quality_breakdown,
                'city': item.city,
                'extraction_method': item.extraction_method,
            },
        )
    if borderline is not None:
        EventReview.objects.create(
            event=event,
            candidate_duplicate_of=borderline,
            source=source,
            review_type=EventReview.TYPE_POSSIBLE_DUPLICATE,
            status=EventReview.STATUS_PENDING,
            similarity_score=similarity,
            details={'matched_title': borderline.event_name, 'new_title': event.event_name},
        )
