"""Azure AI Foundry provider for Relay's live Claude calls.

Why this exists:
    Some organizations require all LLM traffic to flow through their Azure
    AI Foundry instance (instead of the Bedrock path in `claude.py`).
    This module wraps Foundry's OpenAI-compatible Responses API so the
    agent layer can keep its single-call streaming shape.

What's different from Bedrock:
    - Model: `claude-sonnet-4-5` (Foundry's deployed Claude — 4.6 isn't there).
    - API surface: OpenAI Responses API, NOT the Anthropic Messages API.
      Streaming events arrive as `response.output_text.delta`,
      `response.function_call_arguments.delta`, `response.completed`, etc.
    - No native extended thinking. The agent layer uses a "text-as-CoT"
      pattern: the prompt asks the model to write analysis text first,
      then call the structured tool. That text streams as `output_text.delta`
      and the agent layer republishes it as `reasoning` SSE events — so the
      existing frontend reasoning panel keeps working without changes.
    - No Anthropic prompt caching (Foundry doesn't expose it). For a demo
      this is fine; the cost delta isn't material.

Auth (two paths, env-selected):
    FOUNDRY_API_KEY=<key>   → use the Foundry portal API key in api-key header.
    (unset)                 → fall back to DefaultAzureCredential (Entra ID).
                              Requires `az login --tenant <tenant>` once.

Env vars:
    FOUNDRY_PROJECT_ENDPOINT  REQUIRED — your Foundry project endpoint, e.g.
                              https://<resource>.services.ai.azure.com/api/projects/<project>
    FOUNDRY_MODEL             default: claude-sonnet-4-5
    FOUNDRY_API_KEY           optional; static-key auth path
    FOUNDRY_SCOPE             default: https://ai.azure.com/.default
                              (the Bedrock-era 'cognitiveservices.azure.com'
                              scope returns 401 — Foundry wants ai.azure.com)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from openai import AsyncOpenAI

DEFAULT_MODEL = "claude-sonnet-4-5"
DEFAULT_SCOPE = "https://ai.azure.com/.default"

# Lazy-initialised module global so we share one DefaultAzureCredential
# across requests — it internally caches and refreshes tokens.
_credential: Any = None


@dataclass(frozen=True)
class FoundryConfig:
    project_endpoint: str
    model: str
    api_key: str | None  # None → use Entra ID via DefaultAzureCredential
    scope: str

    @classmethod
    def from_env(cls) -> "FoundryConfig":
        endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip()
        if not endpoint:
            raise RuntimeError(
                "FOUNDRY_PROJECT_ENDPOINT is not set. Add it to backend/.env, e.g. "
                "https://<resource>.services.ai.azure.com/api/projects/<project>"
            )
        model = os.environ.get("FOUNDRY_MODEL", "").strip() or DEFAULT_MODEL
        api_key = (os.environ.get("FOUNDRY_API_KEY") or "").strip() or None
        scope = os.environ.get("FOUNDRY_SCOPE", "").strip() or DEFAULT_SCOPE
        return cls(
            project_endpoint=endpoint,
            model=model,
            api_key=api_key,
            scope=scope,
        )

    def _bearer_token(self) -> str:
        global _credential
        try:
            from azure.identity import DefaultAzureCredential
        except ImportError as e:
            raise RuntimeError(
                "Foundry: no FOUNDRY_API_KEY env var and azure-identity is not "
                "installed. Either set FOUNDRY_API_KEY or `pip install azure-identity` "
                "and run `az login --tenant <tenant>`."
            ) from e
        if _credential is None:
            _credential = DefaultAzureCredential()
        try:
            return _credential.get_token(self.scope).token
        except Exception as e:
            raise RuntimeError(
                f"Foundry Entra ID auth failed (run `az login --tenant <your-tenant-id>` "
                f"and verify scope {self.scope}): {e}"
            ) from e

    def build_async_client(self) -> AsyncOpenAI:
        """Construct a fresh AsyncOpenAI pointed at the Foundry endpoint.

        Called per-request. The DefaultAzureCredential caches tokens for
        their full lifetime (~50min) so the per-call cost is microseconds
        when warm.
        """
        base_url = f"{self.project_endpoint}/openai/v1"
        if self.api_key:
            return AsyncOpenAI(
                base_url=base_url,
                api_key=self.api_key,
                default_headers={"api-key": self.api_key},
            )
        token = self._bearer_token()
        return AsyncOpenAI(
            base_url=base_url,
            api_key="unused-with-bearer-token",  # SDK requires non-empty
            default_headers={"Authorization": f"Bearer {token}"},
        )


def describe_config(cfg: FoundryConfig) -> str:
    auth = "api-key" if cfg.api_key else "Entra ID"
    return f"Foundry · {cfg.model} · auth={auth}"
