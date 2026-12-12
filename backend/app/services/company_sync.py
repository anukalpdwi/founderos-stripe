"""
FounderOS Company Sync Ingestion System.

This module establishes the sync connector framework. Connectors are modular
components (e.g. WebsiteConnector, NotionConnector, CRMConnector) that pull
structured state updates and write them as candidate memories.

All writes go through the MemoryManager, meaning ConflictResolver prevents
crawled updates from overriding human-verified facts.
"""
import abc
import logging
from typing import Any, Dict, List, Optional

from app.core.task_context import (
    MemoryImportance,
    MemorySource,
    MemoryType,
    VerificationStatus,
)
from app.learning.memory_manager import MemoryManager

logger = logging.getLogger("founderos.company_sync")


# ---------------------------------------------------------------------------
# Base Sync Connector Class
# ---------------------------------------------------------------------------

class BaseSyncConnector(abc.ABC):
    """Abstract base class for all sync connectors."""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Name of the connector (e.g. 'Website', 'Notion')."""
        pass

    @abc.abstractmethod
    async def sync(self, user_id: str, source_identifier: str) -> Dict[str, Any]:
        """
        Pull details from the source and return extracted company info.
        """
        pass


# ---------------------------------------------------------------------------
# Website Connector Implementation
# ---------------------------------------------------------------------------

class WebsiteConnector(BaseSyncConnector):
    """
    Ingests and parses company websites to extract goals, mission, ICP, and pricing.
    """

    @property
    def name(self) -> str:
        return "Website"

    async def sync(self, user_id: str, source_identifier: str) -> Dict[str, Any]:
        """
        Simulate crawling the website and returning parsed attributes.
        """
        url = source_identifier
        logger.info(f"🌐 Ingestion Connector: Crawling website {url} for user {user_id[:8]}...")

        # In a full build, this would run BeautifulSoup, requests, or a scraper agent.
        # We mock this parse with a clean extraction result for testing and simulation.
        parsed_results = {
            "mission": "To run your startup while you build it.",
            "icp": "Startup founders raising seed or Series A.",
            "pricing": "$99/mo standard plan",
            "features": "Workspace Sync, Memory Manager, Outreach Campaigns",
        }

        logger.info(f"🌐 Ingestion Connector: Scrape complete from {url}.")
        return parsed_results


# ---------------------------------------------------------------------------
# Company Sync Engine
# ---------------------------------------------------------------------------

class CompanySyncEngine:
    """
    Main coordinator for ingesting external startup data.
    """

    def __init__(self, memory_manager: Optional[MemoryManager] = None) -> None:
        self._mgr = memory_manager or MemoryManager()
        self._connectors: Dict[str, BaseSyncConnector] = {}
        
        # Register default connectors
        self.register_connector(WebsiteConnector())

    def register_connector(self, connector: BaseSyncConnector) -> None:
        """Register a source sync connector."""
        self._connectors[connector.name.lower()] = connector
        logger.info(f"🔌 Registered sync connector: '{connector.name}'")

    async def run_sync(
        self,
        user_id: str,
        connector_name: str,
        source_identifier: str,
    ) -> Dict[str, Any]:
        """
        Run ingestion for a given connector and submit values to MemoryManager.
        """
        connector = self._connectors.get(connector_name.lower())
        if not connector:
            raise ValueError(f"No connector registered with name '{connector_name}'")

        # Run extraction
        extracted_data = await connector.sync(user_id, source_identifier)

        # Store candidate memories through MemoryManager -> ConflictResolver
        for key, val in extracted_data.items():
            self._mgr.store(
                user_id=user_id,
                memory_type=MemoryType.COMPANY,
                key=key,
                value=val,
                confidence=0.8,
                confidence_reason=f"Extracted from {connector.name} sync source: {source_identifier}.",
                importance=MemoryImportance.MEDIUM,
                verification=VerificationStatus.AI_GENERATED,
                source=MemorySource.CRAWLER,
            )

        return extracted_data
