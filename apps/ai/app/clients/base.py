"""
The three interfaces every provider implements. The rest of the service only knows these.

    LLMClient.stream(request)        → async iterator of LLMText / LLMToolCall / LLMUsage
    STTClient.transcribe(audio, …)   → text          (+ transcribe_stream: audio chunks → live STTUpdate)
    TTSClient.synthesize(text, …)    → TTSResult(mime, async iterator of audio bytes)

Interrupting (barge-in, client disconnected) is plain asyncio cancellation: no abort signal to pass around.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app.schemas import ChatMessage, ToolCall, ToolInfo

# ── LLM ──


@dataclass
class LLMRequest:
    system: str
    messages: list[ChatMessage]  # user / assistant (with tool_calls) / tool (with tool_call_id + name)
    tools: list[ToolInfo] = field(default_factory=list)
    max_tokens: int | None = None


@dataclass
class LLMText:
    """A piece of the answer: shown / spoken as it arrives."""

    delta: str


@dataclass
class LLMToolCall:
    """The model wants a tool to run. The agent loop executes it and calls the model again."""

    call: ToolCall


@dataclass
class LLMToolStart:
    """The model has STARTED writing a tool call (its arguments are still streaming). Optional: only providers
    that can tell emit it. The voice session uses it to say a short waiting phrase one or two seconds earlier
    than at LLMToolCall, which only comes once the arguments are complete."""

    name: str


@dataclass
class LLMUsage:
    input_tokens: int | None = None  # Anthropic: uncached input only (total = input + cache_creation + cache_read)
    output_tokens: int | None = None
    cache_creation_input_tokens: int | None = None  # prompt cache written (Anthropic), ~1.25x price
    cache_read_input_tokens: int | None = None  # prompt cache hit (Anthropic), ~0.1x price


LLMEvent = LLMText | LLMToolCall | LLMToolStart | LLMUsage


class LLMClient(ABC):
    provider: str
    model: str

    @abstractmethod
    def stream(self, request: LLMRequest) -> AsyncIterator[LLMEvent]:
        """Stream one model response. Implement it as an `async def` generator (with `yield`)."""


# ── Speech ──


@dataclass
class STTUpdate:
    """Live transcription progress. `text` is the whole transcript so far, provisional words included;
    `stable` is its leading part made of final words only (the provider will not change it any more).
    The last update of a stream has final=True and the definitive text."""

    text: str
    final: bool = False
    stable: str = ""


class STTClient(ABC):
    name: str
    # True when transcribe_stream() really transcribes while the audio arrives (real-time WebSocket):
    # the voice session then streams push-to-talk audio as it is recorded and shows partial transcripts.
    streams: bool = False

    @abstractmethod
    async def transcribe(self, audio: bytes, mime: str, hint: str | None = None) -> str:
        """Whole utterance in, text out (the fallback when live transcription is not available or broke).
        `hint`: vocabulary (client / product names, comma-separated) to help the model; the mock returns it as the transcript.
        `mime`: what the browser recorded, usually "audio/webm;codecs=opus" (Safari: "audio/mp4")."""

    async def transcribe_stream(self, audio: AsyncIterator[bytes], mime: str, hint: str | None = None) -> AsyncIterator[STTUpdate]:
        """Live transcription: audio chunks in (MediaRecorder frames while the key is down), STTUpdate out as
        words are recognised, ending with one final=True update soon after the audio ends.
        Used by services/utterance.py when `streams` is True.

        Default: waits for the end of the audio, then one final update from transcribe(). Soniox and Deepgram
        override it with their real-time WebSockets (and set streams = True)."""
        text = await self.transcribe(b"".join([chunk async for chunk in audio]), mime, hint)
        yield STTUpdate(text, final=True, stable=text)


@dataclass
class TTSResult:
    mime: str  # "audio/mpeg" for every real provider (the web player streams mp3), MOCK_TTS_MIME for the mock
    chunks: AsyncIterator[bytes]  # bytes as they arrive (first byte early = low latency)


# An audio tag: a short direction in square brackets (« [chuckles] », « [sighs] ») that an expressive voice model performs
# instead of reading. Any other model would say it aloud: strip_tags() before the text reaches it, or a screen.
AUDIO_TAG = re.compile(r"\[[^\]\n]{1,40}\]\s*")


def strip_tags(text: str) -> str:
    return AUDIO_TAG.sub("", text).strip()


class TagFilter:
    """strip_tags() for a text that arrives in pieces (a tag can be cut between two deltas)."""

    def __init__(self) -> None:
        self.held = ""

    def feed(self, delta: str) -> str:
        text, self.held = AUDIO_TAG.sub("", self.held + delta), ""
        i = text.rfind("[")
        if i != -1 and "]" not in text[i:] and len(text) - i <= 40:  # maybe the beginning of a tag: wait for the rest
            text, self.held = text[:i], text[i:]
        return text

    def flush(self) -> str:
        text, self.held = self.held, ""
        return text


class TTSClient(ABC):
    name: str

    def performs_tags(self, voice: str | None = None) -> bool:
        """Does this voice act audio tags (« [chuckles] »)? When it does not, they are removed before synthesis."""
        return False

    @abstractmethod
    async def synthesize(self, text: str, voice: str | None = None) -> TTSResult:
        """Start synthesis; raise on HTTP errors, then stream the audio through `TTSResult.chunks`."""
