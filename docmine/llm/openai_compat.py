"""
OpenAI-compatible LLM client.

Works with any API that implements the OpenAI chat completions format:
- OpenAI directly
- Azure OpenAI (with base_url override)
- Self-hosted proxies (LiteLLM, vLLM, etc.)
- Any OpenAI-compatible endpoint
"""
import os
import logging
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)


class OpenAICompatClient:
    """Generic OpenAI-compatible chat completions client with vision support."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: str = "gpt-4o",
        timeout: int = 180,
    ):
        """
        Args:
            base_url: API base URL (or OPENAI_BASE_URL env). e.g. http://host:8080
            api_key: API key (or OPENAI_API_KEY env). Pass "none" to skip auth header.
            model: Default model to use.
            timeout: Request timeout in seconds.
        """
        self.base_url = (base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com")).rstrip("/")
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self.model = model
        self.timeout = timeout

        # Build completions URL
        if "/v1" not in self.base_url:
            self.completions_url = f"{self.base_url}/v1/chat/completions"
        else:
            self.completions_url = f"{self.base_url}/chat/completions"

    def chat(
        self,
        messages: List[Dict[str, Any]],
        max_tokens: int = 4000,
        temperature: float = 0.0,
        model: Optional[str] = None,
    ) -> str:
        """
        Send chat completion request.

        Args:
            messages: OpenAI-format messages (role + content, supports vision).
            max_tokens: Max tokens for response.
            temperature: Sampling temperature.
            model: Override default model for this request.

        Returns:
            Response text content.
        """
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key.lower() != "none":
            headers["Authorization"] = f"Bearer {self.api_key}"

        body = {
            "model": model or self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        logger.debug("POST %s model=%s", self.completions_url, body["model"])
        resp = requests.post(self.completions_url, json=body, headers=headers, timeout=self.timeout)
        resp.raise_for_status()

        result = resp.json()
        return result["choices"][0]["message"]["content"]

    def is_available(self) -> bool:
        """Check if the endpoint is reachable."""
        try:
            health_url = self.base_url.replace("/v1", "") + "/health"
            resp = requests.get(health_url, timeout=5)
            if resp.status_code == 200:
                return True
        except Exception:
            pass

        # Fallback: try a minimal completion
        try:
            self.chat(
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=1,
                temperature=0,
            )
            return True
        except Exception:
            return False

    @property
    def name(self) -> str:
        return f"openai-compat/{self.model}@{self.base_url}"
