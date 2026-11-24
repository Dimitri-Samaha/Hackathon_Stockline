"""
One push-to-talk utterance, transcribed WHILE it is recorded (used by WS /voice and WS /voice/command).

    audio_start  → Utterance(stt, mime, hint, on_partial)   opens the provider stream (if stt.streams)
    binary frame → feed(frame)                              forwarded to the provider at once
                     … on_partial(STTUpdate)                partial transcripts, to show while the caller speaks
    audio_end    → await text()                             end of audio: only the last words are left to finalize

With a streaming STT (Soniox, Deepgram, mock) the transcript is ready a few hundred ms after the release, instead
of transcribing the whole recording then. Every frame is also kept: if the live stream breaks (network, provider
error, no final words in time), text() transcribes the whole recording the classic way, so the utterance is never
lost. cancel() (barge-in, client gone) closes the provider stream.
"""

import asyncio
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing

from app.clients import STTClient
from app.clients.base import STTUpdate

from .vocabulary import stt_hint

FINAL_TIMEOUT_S = 5.0  # after audio_end, how long to wait for the live stream's final words before the fallback
# Measured on the real provider: the « final » words came 1,5 s after the end of speech, three quarters of the delay before
# the agent's first sound. What the stream has shown by then is what was said. So: wait this long for the final words, then,
# once the shown text has stopped changing, answer on it. STT_FINAL_WAIT_MS=0 waits for the provider's final as before.
FINAL_WAIT_S = float(os.environ.get("STT_FINAL_WAIT_MS", "0")) / 1000
SETTLED_S, FINAL_WAIT_MAX_S = 0.25, 1.2  # « stopped changing » = no new word for 250 ms; never wait more than 1,2 s this way
# A key held for less than this is a tap (to cut the agent), not a sentence. Measured on the real provider (24/11): a 60 ms
# recording comes back as « Oui. », and a recording with no frame at all makes it wait 28 s for audio, then fail (408).
# Neither is sent to the STT. STT_MIN_HELD_MS=0 turns the tap rule off.
MIN_HELD_S = float(os.environ.get("STT_MIN_HELD_MS", "300")) / 1000
FALLBACK_TIMEOUT_S = 8.0  # the whole recording, transcribed again after the live stream failed: never longer than this


class Utterance:
    def __init__(self, stt: STTClient, mime: str, hint: str | None, on_partial: Callable[[STTUpdate], Awaitable[None]],
                 started: float | None = None):  # fmt: skip
        self.stt, self.mime, self.hint, self.on_partial = stt, mime, hint, on_partial
        self.started = time.monotonic() if started is None else started  # when the key went down (audio_start)
        self.released: float | None = None  # when it came up (audio_end)
        self.frames: list[bytes] = []
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue()  # frames for the live stream, None = end of audio
        self.heard, self.heard_at = "", 0.0  # the latest text the live stream showed (final + provisional words), and when
        self.live = asyncio.create_task(self._listen()) if stt.streams else None

    def feed(self, frame: bytes) -> None:
        self.frames.append(frame)
        self.queue.put_nowait(frame)

    def tap(self) -> bool:
        """The key came up almost at once: nothing was said. (The mock STT answers whatever it is given: never a tap.)"""
        held = (time.monotonic() if self.released is None else self.released) - self.started
        return self.stt.name != "mock" and held < MIN_HELD_S

    async def text(self) -> str:
        """Call at audio_end: the final transcript."""
        self.queue.put_nowait(None)
        if not self.frames and self.stt.name != "mock":
            self.cancel()  # no sound reached us (microphone cut, recording stopped at once): the provider would wait for audio, then fail
            return ""
        if self.live:
            try:
                if FINAL_WAIT_S > 0:
                    t0, wait = time.monotonic(), FINAL_WAIT_S
                    while not self.live.done():
                        await asyncio.wait({self.live}, timeout=wait)
                        waited = time.monotonic() - t0
                        settled = time.monotonic() - self.heard_at >= SETTLED_S
                        if self.live.done() or not self.heard:
                            break  # the final words are there; or nothing was heard yet: wait for the provider as before
                        if settled or waited >= FINAL_WAIT_MAX_S:
                            self.live.cancel()  # closes the provider's socket
                            return self.heard
                        wait = 0.1
                return await asyncio.wait_for(self.live, FINAL_TIMEOUT_S)  # on timeout the stream is cancelled
            except Exception as e:
                print(f"[ai] live STT failed ({type(e).__name__}: {e}): transcribing the whole recording", flush=True)
        hint = await stt_hint(self.stt.name, self.hint)
        return await asyncio.wait_for(self.stt.transcribe(b"".join(self.frames), self.mime, hint), FALLBACK_TIMEOUT_S)

    def cancel(self) -> None:
        if not self.live:
            return
        if not self.live.done():
            self.live.cancel()
        elif not self.live.cancelled():
            self.live.exception()  # a stream that already failed: nobody will read it, that's fine

    async def _audio(self) -> AsyncIterator[bytes]:
        while (frame := await self.queue.get()) is not None:
            yield frame

    async def _listen(self) -> str:
        hint = await stt_hint(self.stt.name, self.hint)  # cached; frames wait in the queue meanwhile
        shown = None
        # aclosing: leaving early (final words, cancellation) closes the provider's socket right away
        async with aclosing(self.stt.transcribe_stream(self._audio(), self.mime, hint)) as updates:  # type: ignore[type-var]
            async for update in updates:
                if update.final:
                    return update.text
                if update.text != shown:
                    shown = update.text
                    self.heard, self.heard_at = update.text, time.monotonic()
                    await self.on_partial(update)
        return shown or ""
