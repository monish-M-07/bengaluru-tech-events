import datetime as dt
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


class ExtractedEventCandidate(BaseModel):
    """Schema-validated candidate extracted from an external source prior to normalization."""

    title: str = Field(..., min_length=3, max_length=240)
    description: str = Field(default='')
    start_datetime_raw: str = Field(default='')
    end_datetime_raw: str = Field(default='')
    event_date: Optional[dt.date] = None
    event_time: Optional[dt.time] = None
    time_known: bool = True
    end_date: Optional[dt.date] = None
    end_time: Optional[dt.time] = None
    timezone_name: str = Field(default='Asia/Kolkata')

    venue: str = Field(default='')
    location: str = Field(default='')
    city: str = Field(default='Bengaluru')
    is_online: bool = False

    organizer: str = Field(default='')
    source_name: str = Field(default='')
    source_url: str = Field(..., min_length=8, max_length=1000)
    registration_url: str = Field(default='')
    image_url: str = Field(default='')

    price: Optional[Decimal] = None
    is_free: Optional[bool] = None
    currency: str = Field(default='INR')

    event_type: str = Field(default='meetup')
    subcategory: str = Field(default='')
    tags: List[str] = Field(default_factory=list)
    external_event_id: str = Field(default='')

    extraction_method: str = Field(default='unknown')
    extraction_confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    ai_fallback_used: bool = False
    raw_payload: Dict[str, Any] = Field(default_factory=dict)

    @field_validator('title', 'description', 'venue', 'location', 'city', 'organizer', 'source_name', mode='before')
    @classmethod
    def _strip_strings(cls, value: Any) -> str:
        if value is None:
            return ''
        return ' '.join(str(value).split()).strip()


class NormalizedEventData(BaseModel):
    """Normalized, classified, quality-scored event payload ready for deduplication & persistence."""

    event_name: str = Field(..., min_length=3, max_length=200)
    date: dt.date
    time: Optional[dt.time] = None
    time_known: bool = True
    end_date: Optional[dt.date] = None
    end_time: Optional[dt.time] = None
    timezone_name: str = 'Asia/Kolkata'

    location: str = Field(..., min_length=2, max_length=255)
    venue: str = Field(default='', max_length=255)
    city: str = Field(default='Bengaluru', max_length=100)
    is_online: bool = False

    source: str = Field(..., min_length=1, max_length=150)
    organizer: str = Field(default='', max_length=200)
    original_source_url: str = Field(..., max_length=1000)
    registration_url: str = Field(default='', max_length=1000)
    url_hash: str = Field(..., max_length=64)
    image_url: str = Field(default='', max_length=1000)

    category: str = Field(default='meetup')
    subcategory: str = Field(default='')
    event_type: str = Field(default='meetup')
    tags: List[str] = Field(default_factory=list)
    description: str = Field(default='')

    price: Optional[Decimal] = None
    is_free: Optional[bool] = None
    currency: str = Field(default='INR', max_length=10)

    extraction_method: str = Field(default='unknown')
    extraction_confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    quality_score: float = Field(default=0.7, ge=0.0, le=1.0)
    quality_breakdown: Dict[str, Any] = Field(default_factory=dict)
    verification_status: str = Field(default='unverified')
    recommended_status: str = Field(default='published')
    review_reason: str = Field(default='')

    event_fingerprint: str = Field(..., max_length=64)
    content_hash: str = Field(..., max_length=64)
    external_event_id: str = Field(default='', max_length=255)
    raw_payload: Dict[str, Any] = Field(default_factory=dict)
