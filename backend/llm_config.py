"""Centralized LLM model configuration.

Edit the defaults below to switch every agent to a different provider/model.
Supported providers (via litellm): openai, gemini, perplexity, ollama.

Examples:
    text_model  = "openai/gpt-4o"          # OpenAI
    text_model  = "gemini/gemini-3-flash-preview"   # Google Gemini
    text_model  = "perplexity/sonar-pro"    # Perplexity
    text_model  = "ollama/llama3"           # Local Ollama

    image_model = "dall-e-3"                # OpenAI DALL-E
    image_model = "gemini/imagen-4.0-generate-001" # Google Gemini
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LLMConfig:
    text_model: str = "perplexity/sonar"
    image_model: str = "gemini/imagen-4.0-generate-001"

    # AEO visibility check — (model, max_angles) pairs.
    # Each model gets up to max_angles blind prompts (3 available).
    # Slow local models should use 1 angle; fast cloud models can use all 3.
    aeo_model_angles: list[tuple[str, int]] = field(default_factory=lambda: [
        # ("ollama/kimi-k2.5:cloud", 1),
        ("gemini/gemini-3-flash-preview", 1),
    ])


PROVIDER_API_KEY_MAP: dict[str, str | None] = {
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "perplexity": "PERPLEXITY_API_KEY",
    "ollama": None,
}

config = LLMConfig()
