from typing import Optional
from pydantic import BaseModel, Field

from djangoapp.models import ModelExecutionLog, ScrapingRun, ScrapingSource
from ..schemas import ExtractedEventCandidate
from ..utils.date_utils import parse_event_datetime
from ..utils.url_utils import canonicalize_url, is_safe_public_url
from .model_provider import get_configured_provider
from .prompts import EVENT_EXTRACTION_SYSTEM_PROMPT, build_extraction_user_prompt


class AiExtractedEventPayload(BaseModel):
    """Strict schema enforced on all LLM fallback responses."""

    title: Optional[str] = Field(default=None, max_length=240)
    start_datetime: Optional[str] = None
    end_datetime: Optional[str] = None
    venue: Optional[str] = None
    location: Optional[str] = None
    city: Optional[str] = None
    is_online: bool = False
    organizer: Optional[str] = None
    description: Optional[str] = None
    registration_url: Optional[str] = None
    is_free: Optional[bool] = None
    is_tech_event: bool = True


def extract_event_with_ai_fallback(
    *,
    page_text: str,
    page_url: str,
    source: Optional[ScrapingSource] = None,
    run: Optional[ScrapingRun] = None,
) -> Optional[ExtractedEventCandidate]:
    """
    Use configured LLM provider strictly as fallback when deterministic extractors miss required fields.
    Validates response via Pydantic and guards URLs/dates deterministically.
    """
    provider = get_configured_provider()
    if provider is None:
        return None

    user_prompt = build_extraction_user_prompt(page_url, page_text)
    raw_json = provider.generate_json(
        system_prompt=EVENT_EXTRACTION_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        task_type=ModelExecutionLog.TASK_EXTRACTION,
        source=source,
        run=run,
    )
    if not raw_json:
        return None

    try:
        parsed = AiExtractedEventPayload.model_validate(raw_json)
    except Exception:
        return None

    if not parsed.is_tech_event or not parsed.title or len(parsed.title.strip()) < 4:
        return None

    parsed_start = parse_event_datetime(parsed.start_datetime)
    if parsed_start.event_date is None:
        # Strict anti-hallucination guard: never create undated AI guesses
        return None

    parsed_end = parse_event_datetime(parsed.end_datetime) if parsed.end_datetime else None

    reg_url = canonicalize_url(page_url)
    if parsed.registration_url:
        safe, _ = is_safe_public_url(parsed.registration_url)
        if safe:
            reg_url = canonicalize_url(parsed.registration_url)

    return ExtractedEventCandidate(
        title=parsed.title.strip(),
        description=(parsed.description or '').strip(),
        start_datetime_raw=parsed.start_datetime or '',
        end_datetime_raw=parsed.end_datetime or '',
        event_date=parsed_start.event_date,
        event_time=parsed_start.event_time,
        time_known=parsed_start.time_known,
        end_date=parsed_end.event_date if parsed_end else None,
        end_time=parsed_end.event_time if parsed_end else None,
        timezone_name=parsed_start.timezone_name,
        venue=(parsed.venue or '').strip(),
        location=(parsed.location or parsed.venue or ('Online' if parsed.is_online else 'Bengaluru')).strip(),
        city=(parsed.city or ('Online' if parsed.is_online else 'Bengaluru')).strip(),
        is_online=parsed.is_online,
        organizer=(parsed.organizer or (source.name if source else '')).strip(),
        source_name=source.name if source else (parsed.organizer or 'AI Extracted'),
        source_url=canonicalize_url(page_url),
        registration_url=reg_url,
        is_free=parsed.is_free,
        extraction_method='ai_fallback',
        extraction_confidence=0.62,
        ai_fallback_used=True,
        raw_payload=raw_json,
    )
