from abc import ABC, abstractmethod
import json
import logging
import time
from typing import Any, Dict, Optional

import requests
from django.conf import settings

from djangoapp.models import ModelExecutionLog, ScrapingRun, ScrapingSource


logger = logging.getLogger('djangoapp.scraping')


class BaseModelProvider(ABC):
    """Abstract provider interface allowing seamless swapping between Ollama, OpenAI, and Gemini."""

    provider_name: str = 'none'

    def __init__(self, model_name: str, timeout: int = 25):
        self.model_name = model_name
        self.timeout = timeout

    @abstractmethod
    def _call_api(self, system_prompt: str, user_prompt: str) -> str:
        """Execute raw model completion request and return text content."""

    def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        task_type: str = ModelExecutionLog.TASK_EXTRACTION,
        source: Optional[ScrapingSource] = None,
        run: Optional[ScrapingRun] = None,
    ) -> Optional[Dict[str, Any]]:
        started = time.monotonic()
        raw_text = ''
        success = False
        err_msg = ''
        try:
            raw_text = self._call_api(system_prompt, user_prompt)
            parsed = _parse_json_object(raw_text)
            if parsed is not None:
                success = True
                return parsed
            err_msg = 'Model returned non-JSON or malformed JSON object'
            return None
        except Exception as exc:
            err_msg = str(exc)[:500]
            logger.warning("AI provider %s failed (%s): %s", self.provider_name, self.model_name, err_msg)
            return None
        finally:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            ModelExecutionLog.objects.create(
                run=run,
                source=source,
                provider=self.provider_name,
                model_name=self.model_name,
                task_type=task_type,
                success=success,
                latency_ms=elapsed_ms,
                prompt_chars=len(system_prompt) + len(user_prompt),
                response_chars=len(raw_text or ''),
                error_message=err_msg,
            )


class OllamaProvider(BaseModelProvider):
    provider_name = 'ollama'

    def __init__(self, base_url: str, model_name: str, timeout: int = 30):
        super().__init__(model_name=model_name, timeout=timeout)
        self.base_url = base_url.rstrip('/')

    def _call_api(self, system_prompt: str, user_prompt: str) -> str:
        resp = requests.post(
            f"{self.base_url}/api/chat",
            json={
                'model': self.model_name,
                'stream': False,
                'format': 'json',
                'messages': [
                    {'role': 'system', 'content': system_prompt},
                    {'role': 'user', 'content': user_prompt},
                ],
                'options': {'temperature': 0.1},
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
        return (payload.get('message') or {}).get('content', '')


class OpenAICompatibleProvider(BaseModelProvider):
    provider_name = 'openai'

    def __init__(self, api_key: str, base_url: str, model_name: str, timeout: int = 25):
        super().__init__(model_name=model_name, timeout=timeout)
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')

    def _call_api(self, system_prompt: str, user_prompt: str) -> str:
        resp = requests.post(
            f"{self.base_url}/chat/completions",
            headers={
                'Authorization': f"Bearer {self.api_key}",
                'Content-Type': 'application/json',
            },
            json={
                'model': self.model_name,
                'temperature': 0.1,
                'response_format': {'type': 'json_object'},
                'messages': [
                    {'role': 'system', 'content': system_prompt},
                    {'role': 'user', 'content': user_prompt},
                ],
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get('choices') or []
        return ((choices[0].get('message') or {}).get('content', '')) if choices else ''


class GeminiProvider(BaseModelProvider):
    provider_name = 'gemini'

    def __init__(self, api_key: str, model_name: str, timeout: int = 25):
        super().__init__(model_name=model_name, timeout=timeout)
        self.api_key = api_key

    def _call_api(self, system_prompt: str, user_prompt: str) -> str:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent"
        resp = requests.post(
            endpoint,
            params={'key': self.api_key},
            headers={'Content-Type': 'application/json'},
            json={
                'systemInstruction': {'parts': [{'text': system_prompt}]},
                'contents': [{'role': 'user', 'parts': [{'text': user_prompt}]}],
                'generationConfig': {
                    'temperature': 0.1,
                    'responseMimeType': 'application/json',
                },
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get('candidates') or []
        if not candidates:
            return ''
        parts = ((candidates[0].get('content') or {}).get('parts')) or []
        return parts[0].get('text', '') if parts else ''


def get_configured_provider() -> Optional[BaseModelProvider]:
    """Instantiate the configured LLM provider only when AI_EXTRACTION_ENABLED is True and keys/config exist."""
    cfg = getattr(settings, 'AI_SETTINGS', {})
    if not cfg.get('ENABLED', False):
        return None

    provider = (cfg.get('PROVIDER') or 'none').strip().lower()
    if provider == 'ollama':
        return OllamaProvider(
            base_url=cfg.get('OLLAMA_BASE_URL', 'http://localhost:11434'),
            model_name=cfg.get('OLLAMA_MODEL', 'llama3.2'),
        )
    if provider == 'openai':
        api_key = (cfg.get('OPENAI_API_KEY') or '').strip()
        if not api_key:
            return None
        return OpenAICompatibleProvider(
            api_key=api_key,
            base_url=cfg.get('OPENAI_BASE_URL', 'https://api.openai.com/v1'),
            model_name=cfg.get('OPENAI_MODEL', 'gpt-4o-mini'),
        )
    if provider == 'gemini':
        api_key = (cfg.get('GEMINI_API_KEY') or '').strip()
        if not api_key:
            return None
        return GeminiProvider(
            api_key=api_key,
            model_name=cfg.get('GEMINI_MODEL', 'gemini-2.0-flash'),
        )
    return None


def _parse_json_object(raw_text: str) -> Optional[Dict[str, Any]]:
    cleaned = (raw_text or '').strip()
    if not cleaned:
        return None
    if cleaned.startswith('```'):
        cleaned = cleaned.strip('`').lstrip('json').strip()
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        obj = json.loads(cleaned[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None
