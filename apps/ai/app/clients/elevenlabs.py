"""ElevenLabs TTS, streaming endpoint: POST /v1/text-to-speech/{voice}/stream → mp3 chunks (audio/mpeg).

Sounding like a person on the phone, not like a narrator:
  - the voice: TTS_VOICE (a French conversational voice of the account; the Voice page lists them and lets you try them);
  - `previous_text`: each sentence is synthesised on its own (first sound sooner), so the provider is told what was said
    just before and keeps the intonation going instead of restarting every sentence on the same note;
  - voice settings, only sent when set in .env: TTS_STABILITY (0–1; lower = livelier, less even), TTS_SIMILARITY (0–1),
    TTS_STYLE (0–1), TTS_SPEED (0.7–1.2; 1 = the voice's own pace).
"""

import os

import httpx

from .base import TTSClient, TTSResult
from .http import ProviderError, body_chunks, http_client, post_stream

# The house voice: a native French conversational voice of the team's ElevenLabs account (« Greg - Voix Française
# Authentique », calm, Parisian). Another account may not have it: the premade voice below then takes over by itself,
# so a clone of the repo with other keys still speaks. TTS_VOICE in .env, or the Voice page's chooser, override it.
FRENCH_VOICE = "OOiDJrD1goukqfTpiySr"
PREMADE_VOICE = "JBFqnCBsd6RMkjVDRZzb"  # multilingual, present on every account
_unavailable: set[str] = set()  # voices this key cannot use (asked once, then skipped)


class ElevenLabsTTS(TTSClient):
    name = "elevenlabs"
    takes_context = True  # synthesize(..., previous_text=…): what was said just before

    def __init__(
        self,
        api_key: str,
        model: str = "eleven_flash_v2_5",  # ~100 ms, French OK, cheapest; eleven_v4_turbo = same latency, more expressive
        voice: str = PREMADE_VOICE,  # the factory passes TTS_VOICE, else the house's French voice (factory.DEFAULT_TTS)
        language: str = "fr",
        http: httpx.AsyncClient | None = None,
    ):
        self.api_key, self.model, self.voice, self.language, self.http = api_key, model, voice, language, http

    def build_body(self, text: str, previous_text: str | None = None) -> dict:
        body = {"text": text, "model_id": self.model}
        if "multilingual_v2" not in self.model:  # language_code is refused by eleven_multilingual_v2
            body["language_code"] = self.language
        if previous_text:
            body["previous_text"] = previous_text[-300:]
        if settings := voice_settings():
            body["voice_settings"] = settings
        return body

    async def _request(self, voice: str, body: dict):
        return await post_stream(
            self.http or http_client(),
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice}/stream?output_format=mp3_44100_128",
            who="elevenlabs tts",
            headers={"xi-api-key": self.api_key},
            json=body,
        )

    async def synthesize(self, text: str, voice: str | None = None, previous_text: str | None = None) -> TTSResult:
        wanted = voice or self.voice
        use = PREMADE_VOICE if wanted in _unavailable else wanted
        try:
            res = await self._request(use, self.build_body(text, previous_text))
        except ProviderError as e:
            # A voice this account does not have, or a setting it refuses: never leave the caller in silence.
            # Say it with the premade voice and the plain request; remember the voice so the next sentence does not wait.
            if use == PREMADE_VOICE or " 401" in str(e) or " 429" in str(e):
                raise
            print(f"[ai] ElevenLabs voice {use} unusable ({e}); falling back to the premade voice", flush=True)
            _unavailable.add(use)
            res = await self._request(PREMADE_VOICE, {"text": text, "model_id": self.model, **({} if "multilingual_v2" in self.model else {"language_code": self.language})})
        return TTSResult("audio/mpeg", body_chunks(res))

    async def voices(self) -> list[dict]:
        """The voices of the account (GET /v1/voices), for the Voice page's chooser: id, name, labels, preview."""
        res = await (self.http or http_client()).get("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": self.api_key}, timeout=10)
        res.raise_for_status()
        out = []
        for v in res.json().get("voices", []):
            labels = v.get("labels") or {}
            french = any((lang.get("language") or "").startswith("fr") for lang in v.get("verified_languages") or []) or labels.get("language") == "fr"
            out.append({"id": v["voice_id"], "name": v.get("name"), "category": v.get("category"), "french": french,
                        "labels": {k: labels[k] for k in ("gender", "age", "accent", "descriptive", "use_case", "language") if labels.get(k)},
                        "previewUrl": v.get("preview_url")})  # fmt: skip
        return sorted(out, key=lambda v: (not v["french"], v["name"] or ""))


def voice_settings() -> dict:
    """Only what is set in .env (an unset field keeps the voice's own setting)."""
    names = {"TTS_STABILITY": "stability", "TTS_SIMILARITY": "similarity_boost", "TTS_STYLE": "style", "TTS_SPEED": "speed"}
    out = {}
    for env, key in names.items():
        try:
            if (raw := os.environ.get(env, "").strip()) != "":
                out[key] = float(raw.replace(",", "."))
        except ValueError:
            pass
    return out
