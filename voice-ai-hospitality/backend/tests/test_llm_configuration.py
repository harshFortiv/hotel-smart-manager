import asyncio
import pytest

from app.services.llm_service import LLMNotConfigured, LLMService


def test_missing_llm_credentials_are_explicit(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "llm_api_key", "")
    with pytest.raises(LLMNotConfigured, match="LLM_API_KEY"):
        asyncio.run(LLMService().respond("Hello"))
