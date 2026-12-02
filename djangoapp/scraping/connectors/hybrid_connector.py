from typing import List

from ..schemas import ExtractedEventCandidate
from .base import BaseConnector, DiscoveredTarget
from .browser_connector import BrowserConnector
from .html_connector import HtmlSelectorConnector
from .structured_data_connector import StructuredDataConnector


class HybridConnector(BaseConnector):
    """
    Default intelligent connector combining JSON-LD / OpenGraph structured extraction,
    declarative HTML selectors, generic HTML fallback, optional Playwright rendering,
    and optional AI fallback extraction.
    """

    def discover(self, limit: int = 15) -> List[DiscoveredTarget]:
        if self.source.requires_browser:
            return BrowserConnector(self.source, self.http_client).discover(limit=limit)

        selectors = self.config.get('selectors') or {}
        if selectors.get('card_selector'):
            return HtmlSelectorConnector(self.source, self.http_client).discover(limit=limit)

        return StructuredDataConnector(self.source, self.http_client).discover(limit=limit)

    def extract_target(self, target: DiscoveredTarget) -> List[ExtractedEventCandidate]:
        if self.source.requires_browser:
            return BrowserConnector(self.source, self.http_client).extract_target(target)

        selectors = self.config.get('selectors') or {}
        if selectors.get('card_selector') or selectors.get('title_selector'):
            return HtmlSelectorConnector(self.source, self.http_client).extract_target(target)

        return StructuredDataConnector(self.source, self.http_client).extract_target(target)
