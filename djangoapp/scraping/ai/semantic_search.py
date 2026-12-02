from collections import Counter
import math
import re
from typing import Dict, Iterable, List, Sequence, Tuple

from djangoapp.models import Event


STOPWORDS = {
    'the', 'a', 'an', 'in', 'on', 'at', 'for', 'to', 'of', 'and', 'or', 'with',
    'by', 'is', 'are', 'from', 'bengaluru', 'bangalore', 'event', 'events',
}


def _tokenize(text: str) -> List[str]:
    tokens = re.findall(r'[a-z0-9+#.]{2,}', (text or '').lower())
    filtered = [t for t in tokens if t not in STOPWORDS]
    # Add character 3-grams for partial word / synonym robustness without heavy ML dependencies
    ngrams: List[str] = []
    for tok in filtered:
        ngrams.append(tok)
        if len(tok) >= 5:
            ngrams.extend(tok[i : i + 3] for i in range(len(tok) - 2))
    return ngrams


def compute_tfidf_cosine_similarity(query: str, documents: Sequence[str]) -> List[float]:
    """Compute TF-IDF cosine similarity in pure Python with zero external native-compile dependencies."""
    if not query.strip() or not documents:
        return [0.0 for _ in documents]

    doc_tokens = [_tokenize(doc) for doc in documents]
    query_tokens = _tokenize(query)
    if not query_tokens:
        return [0.0 for _ in documents]

    num_docs = len(doc_tokens)
    df: Counter[str] = Counter()
    for toks in doc_tokens:
        df.update(set(toks))

    def _tfidf_vec(toks: List[str]) -> Dict[str, float]:
        tf = Counter(toks)
        total = max(len(toks), 1)
        vec: Dict[str, float] = {}
        for term, count in tf.items():
            idf = math.log((1.0 + num_docs) / (1.0 + df.get(term, 0))) + 1.0
            vec[term] = (count / total) * idf
        return vec

    q_vec = _tfidf_vec(query_tokens)
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

    scores: List[float] = []
    for toks in doc_tokens:
        if not toks:
            scores.append(0.0)
            continue
        d_vec = _tfidf_vec(toks)
        d_norm = math.sqrt(sum(v * v for v in d_vec.values())) or 1.0
        dot = sum(val * d_vec.get(term, 0.0) for term, val in q_vec.items())
        scores.append(round(dot / (q_norm * d_norm), 4))

    return scores


def rank_events_semantically(
    query: str,
    events: Iterable[Event],
    *,
    min_score: float = 0.08,
) -> List[Tuple[Event, float]]:
    """Rank events semantically using TF-IDF + trigram vector similarity across title, tags, and description."""
    event_list = list(events)
    if not event_list or not query.strip():
        return []

    docs = [
        f"{ev.event_name} {ev.event_name} {ev.subcategory} {' '.join(ev.tags or [])} {ev.organizer} {ev.location} {ev.description[:400]}"
        for ev in event_list
    ]
    scores = compute_tfidf_cosine_similarity(query, docs)
    ranked = [(ev, sc) for ev, sc in zip(event_list, scores) if sc >= min_score]
    ranked.sort(key=lambda pair: pair[1], reverse=True)
    return ranked
