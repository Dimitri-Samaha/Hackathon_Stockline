"""
Factories: settings (LLM_*, STT_*, TTS_*, JEV_* env vars) → one client of each kind, built once.

To add a provider: write a class implementing LLMClient / STTClient / TTSClient (see base.py)
in a new file, then add a `case` below.
"""

from dataclasses import replace
from functools import cache

from app.config import JevSettings, LLMSettings, STTSettings, TTSSettings, settings

from .anthropic import AnthropicLLM
from .base import LLMClient, STTClient, TTSClient
from .deepgram import DeepgramSTT
from .elevenlabs import ElevenLabsTTS
from .gemini import GeminiLLM
from .gradium import GradiumSTT, GradiumTTS
from .jev import JevClient
from .mock_llm import MockLLM
from .mock_speech import MockSTT, MockTTS
from .openai import OpenAILLM, OpenAISTT, OpenAITTS
from .soniox import SonioxSTT

DEFAULT_MODELS = {"openai": "gpt-4.1-mini", "anthropic": "claude-sonnet-5-5", "gemini": "gemini-2.5-flash"}
# Speech defaults, all fine for French. STT_MODEL / TTS_MODEL / TTS_VOICE override them.
DEFAULT_STT_MODELS = {"openai": "gpt-4o-mini-transcribe", "deepgram": "nova-3", "soniox": "stt-rt-v6", "gradium": "default"}
DEFAULT_TTS = {  # provider → (model, voice)
    "openai": ("gpt-4o-mini-tts", "alloy"),
    # the expressive real-time model (same first-byte latency as flash here, a livelier and more spoken rhythm) and the
    # house's French voice; a refused model falls back to eleven_flash_v2_5, a refused voice to a premade one (clients/elevenlabs.py)
    "elevenlabs": ("eleven_v4_turbo", "OOiDJrD1goukqfTpiySr"),
    "gradium": ("default", "F7Iib4MAyHIRed0x"),  # Armand, flagship fr-FR voice
}


class ConfigError(Exception):
    """A provider is selected but a required setting is missing."""


def need(name: str, value: str) -> str:
    if not value:
        raise ConfigError(f"{name} is required for this provider")
    return value


def make_llm_client(cfg: LLMSettings) -> LLMClient:
    model = cfg.model or DEFAULT_MODELS.get(cfg.provider, "")
    match cfg.provider:
        case "mock":
            return MockLLM()
        case "openai":
            return OpenAILLM(model, need("LLM_API_KEY", cfg.api_key), cfg.base_url or "https://api.openai.com/v1")
        case "openai-compatible":  # Groq, Mistral, OpenRouter, Ollama, vLLM… (API key optional for local servers)
            return OpenAILLM(
                need("LLM_MODEL", model),
                cfg.api_key,
                need("LLM_BASE_URL (e.g. http://localhost:11434/v1)", cfg.base_url),
                provider="openai-compatible",
                include_usage=False,
            )
        case "anthropic":
            return AnthropicLLM(model, need("LLM_API_KEY", cfg.api_key), cfg.base_url or "https://api.anthropic.com", cfg.effort)
        case "gemini":
            return GeminiLLM(model, need("LLM_API_KEY", cfg.api_key), cfg.base_url or "https://generativelanguage.googleapis.com/v1beta")
    raise ConfigError(f'Unknown LLM_PROVIDER "{cfg.provider}" (openai | openai-compatible | anthropic | gemini | mock)')


def make_stt_client(cfg: STTSettings) -> STTClient:
    model, lang = cfg.model or DEFAULT_STT_MODELS.get(cfg.provider, ""), cfg.language
    match cfg.provider:
        case "mock":
            return MockSTT(cfg.mock_text)
        case "openai":
            return OpenAISTT(need("STT_API_KEY", cfg.api_key), model, lang)
        case "deepgram":
            return DeepgramSTT(need("STT_API_KEY", cfg.api_key), model, lang)
        case "soniox":
            return SonioxSTT(need("STT_API_KEY", cfg.api_key), model, lang)
        case "gradium":
            return GradiumSTT(need("STT_API_KEY", cfg.api_key), model, lang)
    raise ConfigError(f'Unknown STT_PROVIDER "{cfg.provider}" (deepgram | soniox | gradium | openai | mock)')


def make_tts_client(cfg: TTSSettings) -> TTSClient:
    model, voice = DEFAULT_TTS.get(cfg.provider, ("", ""))
    model, voice = cfg.model or model, cfg.voice or voice
    match cfg.provider:
        case "mock":
            return MockTTS()
        case "openai":
            return OpenAITTS(need("TTS_API_KEY", cfg.api_key), model, voice)
        case "elevenlabs":
            return ElevenLabsTTS(need("TTS_API_KEY", cfg.api_key), model, voice, cfg.language)
        case "gradium":
            return GradiumTTS(need("TTS_API_KEY", cfg.api_key), model, voice)
    raise ConfigError(f'Unknown TTS_PROVIDER "{cfg.provider}" (elevenlabs | gradium | openai | mock)')


def make_jev_client(cfg: JevSettings) -> JevClient | None:
    """Jev is optional: no JEV_API_KEY → None (agent code checks `if jev:`)."""
    return JevClient(cfg.api_key, cfg.model, cfg.base_url) if cfg.api_key else None


# The clients the service uses, built once from the environment.
@cache
def get_llm_client() -> LLMClient:
    return make_llm_client(settings.llm)


@cache
def get_call_llm_client() -> LLMClient:
    """The model used during calls (the agent's turns, the live coach): CALL_LLM_MODEL if set, else the main one,
    answering without thinking first when CALL_LLM_THINKING says so (the default with Anthropic): a call is real time."""
    model = settings.llm.call_model or settings.llm.model
    if model == settings.llm.model and not settings.llm.call_thinking:
        return get_llm_client()
    client = make_llm_client(replace(settings.llm, model=model))
    if settings.llm.call_thinking and hasattr(client, "thinking"):
        client.thinking = settings.llm.call_thinking
    return client


@cache
def get_fiche_llm_client() -> LLMClient:
    """The model that reads a finished call to update the fiche relation: FICHE_LLM_MODEL if set, else the call model."""
    model = settings.fiche_model or settings.llm.call_model or settings.llm.model
    if model == settings.llm.model:
        return get_llm_client()
    return make_llm_client(replace(settings.llm, model=model))  # its own client: off the voice path, it may think before writing


@cache
def get_coach_llm_client() -> LLMClient:
    """The model of the live coach (services/coach.py): COACH_LLM_MODEL if set, else the call model. Its own client, never
    the agent's: it answers without thinking first (COACH_LLM_THINKING=adaptive lets it think), so that its advice is
    there before the next sentence and its request is over when the agent's next one starts. The agent never waits for it."""
    import os

    model = settings.coach_model or settings.llm.call_model or settings.llm.model
    client = make_llm_client(replace(settings.llm, model=model))
    thinking = os.environ.get("COACH_LLM_THINKING", "disabled").strip().lower()
    if thinking not in ("", "adaptive", "on", "default") and hasattr(client, "thinking"):
        client.thinking = thinking
    return client


@cache
def get_stt_client() -> STTClient:
    return make_stt_client(settings.stt)


@cache
def get_tts_client() -> TTSClient:
    return make_tts_client(settings.tts)


@cache
def get_jev_client() -> JevClient | None:
    """The Jev decision model (clients/jev.py), or None when JEV_API_KEY is not set."""
    return make_jev_client(settings.jev)
