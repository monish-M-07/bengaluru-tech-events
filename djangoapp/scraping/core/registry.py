from typing import Dict, Optional, Type

from djangoapp.models import ScrapingSource
from ..connectors.api_connector import ApiConnector
from ..connectors.base import BaseConnector
from ..connectors.browser_connector import BrowserConnector
from ..connectors.html_connector import HtmlSelectorConnector
from ..connectors.hybrid_connector import HybridConnector
from ..connectors.rss_sitemap_connector import RssSitemapConnector
from ..connectors.structured_data_connector import StructuredDataConnector
from ..utils.http_client import PoliteHttpClient


class SourceRegistry:
    """Central registry mapping declarative ScrapingSource.connector_type values to Connector classes."""

    def __init__(self) -> None:
        self._connectors: Dict[str, Type[BaseConnector]] = {
            ScrapingSource.CONNECTOR_JSON_LD: StructuredDataConnector,
            ScrapingSource.CONNECTOR_HTML: HtmlSelectorConnector,
            ScrapingSource.CONNECTOR_API: ApiConnector,
            ScrapingSource.CONNECTOR_RSS_SITEMAP: RssSitemapConnector,
            ScrapingSource.CONNECTOR_BROWSER: BrowserConnector,
            ScrapingSource.CONNECTOR_HYBRID: HybridConnector,
        }

    def register(self, connector_type: str, connector_cls: Type[BaseConnector]) -> None:
        self._connectors[connector_type] = connector_cls

    def build_connector(
        self,
        source: ScrapingSource,
        *,
        http_client: Optional[PoliteHttpClient] = None,
    ) -> BaseConnector:
        connector_cls = self._connectors.get(source.connector_type)
        if connector_cls is None:
            raise ValueError(f"Unsupported connector_type '{source.connector_type}' on source '{source.slug}'")
        return connector_cls(source=source, http_client=http_client)


default_registry = SourceRegistry()
