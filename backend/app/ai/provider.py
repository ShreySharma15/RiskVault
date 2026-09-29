"""Replaceable structured-extraction provider interface; API keys stay server-side."""
from abc import ABC, abstractmethod
from typing import Any


class ExtractionProvider(ABC):
    @abstractmethod
    async def extract(self, document_text: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Return schema-constrained fields; absent facts must be null with no invented evidence."""
        raise NotImplementedError


class DemoProvider(ExtractionProvider):
    async def extract(self, document_text: str, schema: dict[str, Any]) -> dict[str, Any]:
        # Credentials and external services are intentionally not needed for demo mode.
        return {"fields": [], "provider": "demo", "structured": True}
