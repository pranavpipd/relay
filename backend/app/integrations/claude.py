"""Claude provider config — Bedrock by default, first-party API as a fallback.

Mirrors the pattern of `app/integrations/readai.py` and `salesforce.py`:
env-driven config, a frozen dataclass, a `from_env()` classmethod, and a clean
factory that hands back a ready-to-use async client. Keeps the agent module
provider-agnostic.

Selection:
    CLAUDE_PROVIDER = "bedrock" (default) | "anthropic"

Bedrock (default):
    CLAUDE_MODEL          = "anthropic.claude-sonnet-4-6" (default)
    AWS_REGION            = "us-east-1" (default; reads from ~/.aws/config too)
    AWS_PROFILE           = "default" (default)
    AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_SESSION_TOKEN  (optional — falls back to boto3 chain)

Anthropic (fallback):
    CLAUDE_MODEL          = "claude-sonnet-4-6"
    ANTHROPIC_API_KEY     = "sk-ant-..."

Verified against the live Bedrock catalog in us-east-1 — `anthropic.claude-sonnet-4-6`
is ACTIVE on the configured AWS profile — check your Bedrock model access.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from anthropic import AsyncAnthropic, AsyncAnthropicBedrock

Provider = Literal["bedrock", "anthropic"]


@dataclass(frozen=True)
class ClaudeConfig:
    provider: Provider
    model: str
    # Bedrock-specific
    aws_region: str | None = None
    aws_profile: str | None = None
    # Anthropic-specific
    api_key: str | None = None

    @classmethod
    def from_env(cls) -> "ClaudeConfig":
        provider = (os.environ.get("CLAUDE_PROVIDER") or "bedrock").strip().lower()
        if provider not in ("bedrock", "anthropic"):
            raise RuntimeError(
                f"CLAUDE_PROVIDER must be 'bedrock' or 'anthropic'; got {provider!r}"
            )

        if provider == "bedrock":
            return cls(
                provider="bedrock",
                # Bedrock requires an inference-profile ID for Claude 4.5+ models.
                # `us.anthropic.claude-sonnet-4-6` is the cross-region profile;
                # the bare foundation-model ID errors with "on-demand throughput
                # isn't supported" — see commit log.
                model=os.environ.get("CLAUDE_MODEL", "us.anthropic.claude-sonnet-4-6"),
                aws_region=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1",
                aws_profile=os.environ.get("AWS_PROFILE", "default"),
            )

        # provider == "anthropic"
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                "CLAUDE_PROVIDER=anthropic but ANTHROPIC_API_KEY is missing from env."
            )
        return cls(
            provider="anthropic",
            model=os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6"),
            api_key=api_key,
        )

    def build_async_client(self) -> AsyncAnthropic | AsyncAnthropicBedrock:
        """Construct the async client for whichever provider is configured.

        Bedrock auth follows the standard boto3 credential chain (env →
        ~/.aws/credentials profile → IAM role). We only pass `aws_region` /
        `aws_profile` so the SDK doesn't have to guess; explicit access keys
        only flow through if set in the environment.
        """
        if self.provider == "bedrock":
            return AsyncAnthropicBedrock(
                aws_region=self.aws_region,
                aws_profile=self.aws_profile,
            )
        return AsyncAnthropic(api_key=self.api_key)


def describe_config(cfg: ClaudeConfig) -> str:
    """One-line human label for logs / startup banners."""
    if cfg.provider == "bedrock":
        return f"Bedrock · {cfg.model} · region={cfg.aws_region} · profile={cfg.aws_profile}"
    return f"Anthropic API · {cfg.model}"
