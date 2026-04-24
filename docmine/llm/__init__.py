"""
LLM interfaces — local (Ollama) and cloud (OpenAI) with smart routing.

The router decides which model to use based on task complexity,
keeping costs minimal for structured data that's already extracted.
"""

from __future__ import annotations

import json
import logging
import os
from abc import ABC, abstractmethod
from typing import Any, Optional

import requests

logger = logging.getLogger(__name__)


class LLMInterface(ABC):
    """Abstract LLM interface."""

    @abstractmethod
    def generate(self, prompt: str, system: str = "") -> str:
        pass

    @abstractmethod
    def is_available(self) -> bool:
        pass

    @property
    @abstractmethod
    def name(self) -> str:
        pass


class OllamaLLM(LLMInterface):
    """Local Ollama models (free, private)."""

    def __init__(self, model: str = "llama3.2", base_url: str = "http://localhost:11434", timeout: int = 120):
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    @property
    def name(self) -> str:
        return f"ollama/{self._model}"

    def generate(self, prompt: str, system: str = "") -> str:
        url = f"{self._base_url}/api/generate"
        payload = {
            "model": self._model,
            "prompt": prompt,
            "system": system,
            "stream": False,
            "options": {"temperature": 0.1},
        }
        resp = requests.post(url, json=payload, timeout=self._timeout)
        resp.raise_for_status()
        return resp.json().get("response", "")

    def is_available(self) -> bool:
        try:
            resp = requests.get(f"{self._base_url}/api/tags", timeout=5)
            return resp.status_code == 200
        except Exception:
            return False


class OpenAILLM(LLMInterface):
    """OpenAI API models."""

    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None,
                 max_tokens: int = 4000, temperature: float = 0.1):
        try:
            import openai
            self._client = openai.OpenAI(api_key=api_key or os.getenv("OPENAI_API_KEY"))
        except ImportError:
            raise ImportError("pip install openai")
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature

    @property
    def name(self) -> str:
        return f"openai/{self._model}"

    def generate(self, prompt: str, system: str = "") -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        resp = self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            max_tokens=self._max_tokens,
            temperature=self._temperature,
        )
        return resp.choices[0].message.content.strip()

    def is_available(self) -> bool:
        try:
            self.generate("test", system="reply with 'ok'")
            return True
        except Exception:
            return False


class LLMRouter:
    """Routes tasks to appropriate models based on complexity.
    
    Complexity tiers:
      - none:   No LLM needed (deterministic extraction handled it)
      - low:    Simple summarization, local model fine
      - medium: Analysis requiring reasoning, cheap cloud model
      - high:   Cross-document intelligence, best model
    """

    def __init__(self, models: dict[str, LLMInterface] | None = None):
        self._models: dict[str, LLMInterface] = models or {}
        self._tier_preferences = {
            "low": ["local", "cheap_cloud", "cloud"],
            "medium": ["cheap_cloud", "cloud", "local"],
            "high": ["cloud", "cheap_cloud"],
        }

    def register(self, tier: str, llm: LLMInterface):
        """Register an LLM for a tier: 'local', 'cheap_cloud', 'cloud'."""
        self._models[tier] = llm

    def route(self, prompt: str, complexity: str = "low", system: str = "") -> tuple[str, str]:
        """Route to best available model. Returns (response, model_name)."""
        preferences = self._tier_preferences.get(complexity, ["local"])

        for tier in preferences:
            llm = self._models.get(tier)
            if llm and llm.is_available():
                logger.info("Routing %s task to %s", complexity, llm.name)
                response = llm.generate(prompt, system=system)
                return response, llm.name

        raise RuntimeError(f"No LLM available for complexity={complexity}")

    @classmethod
    def auto_configure(cls) -> "LLMRouter":
        """Auto-detect available models and build a router.
        
        Priority:
          1. OPENAI_BASE_URL (any OpenAI-compatible endpoint)
          2. OPENAI_API_KEY (direct OpenAI)
          3. Ollama (local)
        """
        from .openai_compat import OpenAICompatClient

        router = cls()

        # Try OpenAI-compatible endpoint (self-hosted proxy, etc.)
        base_url = os.getenv("OPENAI_BASE_URL")
        if base_url:
            model = os.getenv("OPENAI_MODEL", "gpt-4o")
            vision_model = os.getenv("OPENAI_VISION_MODEL", model)
            try:
                client = OpenAICompatClient(base_url=base_url, model=model)
                router.register("cloud", client)
                logger.info("Auto-configured OpenAI-compatible endpoint: %s model=%s", base_url, model)

                # Register a cheap tier with a smaller model if available
                cheap_model = os.getenv("OPENAI_CHEAP_MODEL")
                if cheap_model:
                    cheap_client = OpenAICompatClient(base_url=base_url, model=cheap_model)
                    router.register("cheap_cloud", cheap_client)
                    logger.info("Auto-configured cheap model: %s", cheap_model)
            except Exception as e:
                logger.warning("Failed to configure OpenAI-compatible endpoint: %s", e)
        
        # Try direct OpenAI (only if no base_url override)
        elif os.getenv("OPENAI_API_KEY"):
            try:
                cheap = OpenAILLM(model="gpt-4o-mini")
                router.register("cheap_cloud", cheap)
                logger.info("Auto-configured OpenAI gpt-4o-mini (cheap_cloud)")

                full = OpenAILLM(model="gpt-4o")
                router.register("cloud", full)
                logger.info("Auto-configured OpenAI gpt-4o (cloud)")
            except Exception:
                pass

        # Try Ollama (local/free)
        try:
            ollama = OllamaLLM()
            if ollama.is_available():
                router.register("local", ollama)
                logger.info("Auto-configured Ollama (local)")
        except Exception:
            pass

        return router
