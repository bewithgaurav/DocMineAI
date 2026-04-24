"""
Azure OpenAI LLM client with vision support.
"""
import os
from typing import Any, Dict, List, Optional


class AzureOpenAIClient:
    """Azure OpenAI client for vision + chat completions."""
    
    def __init__(
        self,
        endpoint: Optional[str] = None,
        api_key: Optional[str] = None,
        deployment: str = "gpt-4o",
        api_version: str = "2024-10-21"
    ):
        """
        Args:
            endpoint: Azure OpenAI endpoint (or from AZURE_OPENAI_ENDPOINT env)
            api_key: API key (or from AZURE_OPENAI_KEY env)
            deployment: Deployment name
            api_version: API version
        """
        self.endpoint = endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        self.api_key = api_key or os.getenv("AZURE_OPENAI_KEY")
        self.deployment = deployment
        self.api_version = api_version
        
        if not self.endpoint or not self.api_key:
            raise ValueError("Azure OpenAI endpoint and API key required")
        
        # Remove trailing slash
        self.endpoint = self.endpoint.rstrip("/")
        self.url = f"{self.endpoint}/openai/deployments/{self.deployment}/chat/completions?api-version={self.api_version}"
    
    def chat(
        self,
        messages: List[Dict[str, Any]],
        max_tokens: int = 4000,
        temperature: float = 0.0,
        timeout: int = 180
    ) -> str:
        """
        Send chat completion request.
        
        Args:
            messages: List of message dicts (role + content)
            max_tokens: Max tokens for response
            temperature: Sampling temperature
            timeout: Request timeout in seconds
            
        Returns:
            Response text
        """
        import requests
        
        headers = {
            "api-key": self.api_key,
            "Content-Type": "application/json"
        }
        
        body = {
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature
        }
        
        resp = requests.post(self.url, json=body, headers=headers, timeout=timeout)
        resp.raise_for_status()
        
        result = resp.json()
        return result["choices"][0]["message"]["content"]
