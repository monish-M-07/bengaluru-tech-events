from dataclasses import dataclass
import re
from typing import List, Tuple

from djangoapp.models import Event


CATEGORY_RULES: List[Tuple[str, str, Tuple[str, ...]]] = [
    (
        Event.CATEGORY_AI,
        'AI, LLMs & Agents',
        (
            'generative ai', 'genai', 'llm', 'large language model', 'ai agent', 'agentic',
            'artificial intelligence', 'deep learning', 'machine learning', 'neural network',
            'rag', 'retrieval augmented', 'langchain', 'langgraph', 'pytorch', 'tensorflow',
            'transformer', 'huggingface', 'openai', 'gemini', 'claude', 'mistral', 'computer vision',
            'nlp', 'mlops', 'fine-tuning', 'embedding', 'vector database', 'ai summit', 'ai meetup',
        ),
    ),
    (
        Event.CATEGORY_CLOUD,
        'Cloud, DevOps & Security',
        (
            'kubernetes', 'k8s', 'docker', 'container', 'cloud native', 'cncf', 'aws', 'azure',
            'google cloud', 'gcp', 'devops', 'sre', 'terraform', 'ansible', 'gitops', 'cicd',
            'ci/cd', 'observability', 'opentelemetry', 'prometheus', 'serverless', 'microservices',
            'cybersecurity', 'security', 'infosec', 'owasp', 'devsecops', 'zero trust', 'linux',
        ),
    ),
    (
        Event.CATEGORY_DATA,
        'Data Science & Engineering',
        (
            'data science', 'data engineering', 'pydata', 'pandas', 'spark', 'kafka', 'flink',
            'snowflake', 'databricks', 'dbt', 'airflow', 'etl', 'analytics', 'big data',
            'duckdb', 'lakehouse', 'data warehouse', 'sql', 'postgres', 'postgresql', 'clickhouse',
            'statistics', 'bi ',
        ),
    ),
    (
        Event.CATEGORY_WEB,
        'Software, Web & Python',
        (
            'python', 'django', 'fastapi', 'flask', 'javascript', 'typescript', 'react', 'next.js',
            'nextjs', 'node.js', 'nodejs', 'vue', 'angular', 'web dev', 'web development', 'frontend',
            'backend', 'full stack', 'fullstack', 'api', 'graphql', 'rust', 'golang', 'go ', 'java',
            'spring boot', 'kotlin', 'flutter', 'android', 'ios', 'software engineering', 'architecture',
            'open source', 'foss', 'bangpypers',
        ),
    ),
    (
        Event.CATEGORY_MEETUP,
        'Startup & Tech Community',
        (
            'startup', 'founder', 'entrepreneur', 'cto', 'product management', 'product launch',
            'saas', 'hackathon', 'community', 'tech meetup', 'developer', 'builders', 'indie hacker',
            'demo day', 'venture', 'engineering',
        ),
    ),
]

EVENT_TYPE_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    (Event.TYPE_HACKATHON, ('hackathon', 'buildathon', 'code jam', 'hack day')),
    (Event.TYPE_WORKSHOP, ('workshop', 'hands-on', 'hands on', 'bootcamp', 'lab ', 'codelab')),
    (Event.TYPE_MASTERCLASS, ('masterclass', 'deep dive')),
    (Event.TYPE_CONFERENCE, ('conference', 'conf ', 'pycon', 'kubecon', 'jsconf', 'reactconf')),
    (Event.TYPE_SUMMIT, ('summit', 'symposium', 'congress', 'forum')),
    (Event.TYPE_WEBINAR, ('webinar', 'livestream', 'live stream', 'online session')),
    (Event.TYPE_PANEL, ('panel', 'fireside chat', 'roundtable')),
    (Event.TYPE_LAUNCH, ('product launch', 'launch event', 'demo day')),
    (Event.TYPE_TALK, ('tech talk', 'lightning talk', 'research talk', 'colloquium', 'seminar')),
    (Event.TYPE_MEETUP, ('meetup', 'chapter', 'community night', 'mixer')),
]

NON_TECH_EXCLUSIONS = (
    'yoga', 'zumba', 'cooking', 'baking', 'pottery', 'standup comedy', 'comedy open mic',
    'dating mixer', 'singles mixer', 'tarot', 'astrology', 'music concert', 'bollywood night',
    'dj night', 'wedding expo', 'real estate fair',
)


@dataclass
class ClassificationResult:
    category: str
    subcategory: str
    event_type: str
    tags: List[str]
    tech_relevance_score: float
    is_tech_relevant: bool


def classify_event(
    *,
    title: str,
    description: str = '',
    existing_tags: List[str] | None = None,
    default_category: str = Event.CATEGORY_MEETUP,
) -> ClassificationResult:
    """
    Hybrid deterministic taxonomy classifier mapping tech events into existing UI categories
    plus granular subcategories, event_type, keyword tags, and tech-relevance confidence.
    """
    combined = f"{title} {description} {' '.join(existing_tags or [])}".lower()

    best_category = default_category if default_category in dict(Event.CATEGORY_CHOICES) else Event.CATEGORY_MEETUP
    best_subcategory = 'Technology Community'
    best_hits = 0
    matched_tags: List[str] = [t.strip().lower() for t in (existing_tags or []) if t.strip()]

    for cat_key, subcat_label, keywords in CATEGORY_RULES:
        hits = 0
        for kw in keywords:
            pattern = r'\b' + re.escape(kw.strip()) + (r'\b' if kw.strip()[-1].isalnum() else '')
            if re.search(pattern, combined, re.IGNORECASE):
                hits += 1
                clean_tag = kw.strip().lower()
                if clean_tag not in matched_tags:
                    matched_tags.append(clean_tag)
        # Boost direct title matches
        for kw in keywords[:10]:
            if kw.strip() in title.lower():
                hits += 1
        if hits > best_hits:
            best_hits = hits
            best_category = cat_key
            best_subcategory = subcat_label

    event_type = Event.TYPE_MEETUP
    for etype, keywords in EVENT_TYPE_RULES:
        if any(kw in combined for kw in keywords):
            event_type = etype
            break

    has_exclusion = any(excl in combined for excl in NON_TECH_EXCLUSIONS)
    tech_hits = best_hits

    if has_exclusion and tech_hits < 2:
        tech_score = 0.15
        is_tech = False
    elif tech_hits >= 3:
        tech_score = 0.95
        is_tech = True
    elif tech_hits >= 1:
        tech_score = 0.80
        is_tech = True
    else:
        # Neutral tech signal: check broad engineering terms
        broad = any(w in combined for w in ('tech', 'developer', 'engineer', 'software', 'code', 'cloud', 'ai', 'data'))
        tech_score = 0.65 if broad else 0.35
        is_tech = broad

    return ClassificationResult(
        category=best_category,
        subcategory=best_subcategory,
        event_type=event_type,
        tags=list(dict.fromkeys(matched_tags))[:12],
        tech_relevance_score=round(tech_score, 3),
        is_tech_relevant=is_tech,
    )
