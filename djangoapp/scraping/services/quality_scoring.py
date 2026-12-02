from dataclasses import dataclass
from typing import Dict

from djangoapp.models import Event


@dataclass
class QualityAssessment:
    quality_score: float
    breakdown: Dict[str, float]
    verification_status: str
    recommended_status: str
    review_reason: str


def assess_event_quality(
    *,
    title: str,
    has_date: bool,
    time_known: bool,
    is_expired: bool,
    location: str,
    city: str,
    is_online: bool,
    description: str,
    source_url: str,
    registration_url: str,
    is_tech_relevant: bool,
    tech_relevance_score: float,
    extraction_confidence: float,
    source_trust_score: float,
) -> QualityAssessment:
    """
    Compute an explainable quality score [0.0, 1.0] and determine whether an event
    should auto-publish, enter moderation review, or be marked expired.
    """
    breakdown: Dict[str, float] = {}

    breakdown['title'] = 0.15 if len(title.strip()) >= 8 else 0.08
    breakdown['schedule'] = (0.20 if has_date else 0.0) + (0.05 if time_known else 0.0)

    loc_score = 0.0
    if city.lower() == 'bengaluru' or 'bengaluru' in location.lower() or 'bangalore' in location.lower():
        loc_score = 0.15
    elif is_online or location:
        loc_score = 0.10
    breakdown['location'] = loc_score

    desc_len = len((description or '').strip())
    breakdown['description'] = 0.10 if desc_len >= 60 else (0.05 if desc_len >= 15 else 0.0)
    breakdown['urls'] = 0.10 if (source_url and registration_url) else (0.06 if source_url else 0.0)
    breakdown['tech_relevance'] = round(0.15 * min(1.0, max(0.0, tech_relevance_score)), 3)
    breakdown['source_trust'] = round(0.10 * min(1.0, max(0.0, source_trust_score)), 3)

    total = round(min(1.0, sum(breakdown.values()) * (0.7 + 0.3 * extraction_confidence)), 3)

    review_reason = ''
    recommended_status = Event.STATUS_PUBLISHED
    verification_status = Event.VERIFICATION_UNVERIFIED

    city_lower = (city or '').strip().lower()
    in_scope_city = city_lower in ('bengaluru', 'bangalore', 'online', '') or (
        'bengaluru' in location.lower() or 'bangalore' in location.lower() or is_online
    )

    if is_expired:
        recommended_status = Event.STATUS_EXPIRED
        verification_status = Event.VERIFICATION_VERIFIED if total >= 0.65 else Event.VERIFICATION_UNVERIFIED
    elif not in_scope_city:
        recommended_status = Event.STATUS_PENDING
        verification_status = Event.VERIFICATION_FLAGGED
        review_reason = 'city_mismatch'
    elif not is_tech_relevant:
        recommended_status = Event.STATUS_PENDING
        verification_status = Event.VERIFICATION_FLAGGED
        review_reason = 'suspicious_content'
    elif total < 0.48 or not has_date:
        recommended_status = Event.STATUS_PENDING
        verification_status = Event.VERIFICATION_FLAGGED
        review_reason = 'low_confidence'
    elif total >= 0.72 and source_trust_score >= 0.75:
        verification_status = Event.VERIFICATION_VERIFIED

    return QualityAssessment(
        quality_score=total,
        breakdown=breakdown,
        verification_status=verification_status,
        recommended_status=recommended_status,
        review_reason=review_reason,
    )
