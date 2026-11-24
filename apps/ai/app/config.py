"""
Configuration, read once from the environment at import time.

The repo-root `.env` (see `.env.example`) is loaded if present; real environment variables win.
Every setting has a default, so with no `.env` at all the service runs on the mock providers.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# apps/ai/app/config.py → the repo root is three folders up.
REPO_ROOT = Path(__file__).resolve().parents[3]

load_dotenv(REPO_ROOT / ".env", override=False)  # never overrides variables already set


def env(name: str, default: str = "") -> str:
    """An environment variable, trimmed; empty counts as unset."""
    return os.environ.get(name, "").strip() or default


@dataclass(frozen=True)
class LLMSettings:
    provider: str  # openai | openai-compatible | anthropic | gemini | mock
    model: str  # empty → the provider's default model
    api_key: str
    base_url: str  # empty → the provider's public endpoint
    effort: str  # anthropic only: low | medium | high
    call_model: str = ""  # model for outbound calls (short prompt, narrow dialogue); empty → same as `model`
    call_thinking: str = ""  # anthropic, during calls: "disabled" = the model answers without thinking first; empty = its default


@dataclass(frozen=True)
class STTSettings:
    provider: str  # openai | deepgram | soniox | gradium | mock
    api_key: str
    model: str  # empty → the provider's default model (see clients/factory.py)
    language: str  # ISO code of what the caller speaks
    mock_text: str  # what the mock STT "hears"


@dataclass(frozen=True)
class TTSSettings:
    provider: str  # openai | elevenlabs | gradium | mock
    api_key: str
    model: str  # empty → the provider's default model
    voice: str  # empty → the provider's default (French) voice
    language: str  # elevenlabs language_code; Gradium / OpenAI follow the voice and the text


@dataclass(frozen=True)
class JevSettings:
    api_key: str  # empty → no Jev client (get_jev_client() returns None)
    base_url: str
    model: str


@dataclass(frozen=True)
class Settings:
    port: int
    erp_api_url: str
    data_dir: Path  # data pack (separate repo); relative paths are resolved from the repo root
    max_steps: int  # max model ↔ tools round-trips per turn
    llm: LLMSettings
    stt: STTSettings
    tts: TTSSettings
    jev: JevSettings  # optional decision model, used next to the LLM (clients/jev.py)
    order_desk: bool = True  # a voice session opened with desk=true is an inbound order call (VOICE_DESK=0: always the general agent)
    fiche_auto: bool = True  # every call is recorded and, once over, read to update the fiche of the client / supplier (FICHE_AUTO=0: off)
    fiche_model: str = ""  # model that reads the call afterwards; empty → the call model (fast, off the voice path anyway)
    fiche_idle_seconds: float = 45.0  # a call with no new turn for that long is considered over
    coach: bool = True  # during a call a second agent reads each turn against the fiche and gives advice (COACH=0: off)
    coach_to_agent: bool = True  # the advice also reaches the voice agent, as « what a colleague tells you » in its brief (COACH_TO_AGENT=0: shown on the page only)
    coach_live: bool = False  # COACH_LIVE=1: the advice is ALSO added as a note to each sentence of the caller (measured: the model then thinks 2 to 4 s before most answers)
    coach_model: str = ""  # model of the coach; empty → the call model (it must answer within a turn)


settings = Settings(
    port=int(env("AI_PORT", "4100")),
    erp_api_url=env("ERP_API_URL", "http://localhost:4000").rstrip("/"),
    data_dir=(REPO_ROOT / env("DATA_DIR", "../hackathon-data")).resolve(),
    max_steps=int(env("AGENT_MAX_STEPS", "8")),
    llm=LLMSettings(
        provider=env("LLM_PROVIDER", "mock").lower(),
        model=env("LLM_MODEL"),
        api_key=env("LLM_API_KEY"),
        base_url=env("LLM_BASE_URL"),
        effort=env("LLM_EFFORT", "low"),
        # Outbound calls run on a short prompt and a narrow dialogue: the fastest model is enough (measured in DECISIONS.md).
        call_model=env("CALL_LLM_MODEL", "claude-haiku-5-5" if env("LLM_PROVIDER", "mock").lower() == "anthropic" else ""),
        # CALL_LLM_THINKING=disabled: the call model answers without thinking first. Measured (24/11): every turn under a
        # second, but the rules of a call are less well kept (it gave away its maximum price, did not hang up on the wrong
        # person). Left to the model by default; the prompt is kept simple enough for it to think little (DECISIONS.md).
        call_thinking={"adaptive": "", "on": "", "default": ""}.get(env("CALL_LLM_THINKING").lower(), env("CALL_LLM_THINKING").lower()),
    ),
    stt=STTSettings(
        provider=env("STT_PROVIDER", "mock").lower(),
        api_key=env("STT_API_KEY"),
        model=env("STT_MODEL"),
        language=env("STT_LANGUAGE", "fr"),
        mock_text=env("MOCK_STT_TEXT", "Bonjour, il vous reste du bar ?"),
    ),
    tts=TTSSettings(
        provider=env("TTS_PROVIDER", "mock").lower(),
        api_key=env("TTS_API_KEY"),
        model=env("TTS_MODEL"),
        voice=env("TTS_VOICE"),
        language=env("TTS_LANGUAGE", "fr"),
    ),
    jev=JevSettings(
        api_key=env("JEV_API_KEY"),
        base_url=env("JEV_BASE_URL", "https://api.typesafe.ai").rstrip("/"),
        model=env("JEV_MODEL", "jev-latest"),
    ),
    order_desk=env("VOICE_DESK", "1") != "0",
    fiche_auto=env("FICHE_AUTO", "1") != "0",
    fiche_model=env("FICHE_LLM_MODEL"),
    fiche_idle_seconds=float(env("FICHE_IDLE_SECONDS", "45")),
    coach=env("COACH", "1") != "0",
    coach_to_agent=env("COACH_TO_AGENT", "1") != "0",
    coach_live=env("COACH_LIVE", "0") == "1",
    coach_model=env("COACH_LLM_MODEL"),
)
