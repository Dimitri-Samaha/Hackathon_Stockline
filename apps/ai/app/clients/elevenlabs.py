"""ElevenLabs TTS, streamed mp3 (audio/mpeg). Two families of models, two routes:

  fast         eleven_flash_v2_5 …            POST /v1/text-to-speech/{voice}/stream
  expressive   eleven_v4_turbo, eleven_v3_…   POST /v1/text-to-dialogue/stream   (one input = one voice)

The expressive models act the text more like a person does and perform audio tags written in square brackets
(« [chuckles] », « [sighs] »); the fast ones would read a tag aloud, so tags are removed before they get the text.

Sounding like a person on the phone, not like a narrator:
  - the voice: TTS_VOICE (a French conversational voice of the account; the Voice page lists them and lets you try them);
  - the model: TTS_MODEL;
  - `previous_text`: each sentence is synthesised on its own (first sound sooner), so the provider is told what was said
    just before and keeps the intonation going instead of restarting every sentence on the same note;
  - settings, only sent when set: TTS_STABILITY (0–1; lower = livelier, less even), TTS_SIMILARITY (0–1), and for the fast
    models TTS_STYLE (0–1) and TTS_SPEED (0.7–1.2); TTS_EFFECT (expressive models: a filter preset of the provider,
    « phone » = the sound of a phone line).

A voice can carry its own model and settings, which is how the Voice page tries them without a restart:
    "<voice id>|model=eleven_v4_turbo|stability=0.4|effect=phone"        (every part after the id is optional)

Whatever is asked, the caller is never left in silence: a model or a voice this account refuses falls back to the fast
model, then to a premade voice, and the working pair is remembered for the next sentence.
"""

import os

import httpx

from .base import TTSClient, TTSResult, strip_tags
from .http import ProviderError, body_chunks, http_client, post_stream

API = "https://api.elevenlabs.io"
# The house voice: a native French conversational voice of the team's ElevenLabs account (« Greg - Voix Française
# Authentique », calm, Parisian). Another account may not have it: the premade voice below then takes over by itself,
# so a clone of the repo with other keys still speaks. TTS_VOICE in .env, or the Voice page's chooser, override it.
FRENCH_VOICE = "OOiDJrD1goukqfTpiySr"
PREMADE_VOICE = "JBFqnCBsd6RMkjVDRZzb"  # multilingual, present on every account
FAST_MODEL = "eleven_flash_v2_5"  # ~100 ms, the fallback of every other model
EXPRESSIVE = ("eleven_v3", "eleven_v4")  # model families served by the text-to-dialogue route; they perform audio tags
_works: dict[tuple[str, str], tuple[str, str]] = {}  # (model, voice) asked → the pair that answered (asked once, then reused)


def is_expressive(model: str) -> bool:
    return model.startswith(EXPRESSIVE)


def parse_voice(spec: str | None) -> tuple[str | None, dict[str, str]]:
    """« id|model=…|stability=… » → (id, options). A plain id has no option."""
    if not spec:
        return None, {}
    voice, *rest = spec.split("|")
    return voice.strip() or None, {k.strip(): v.strip() for k, _, v in (p.partition("=") for p in rest) if v.strip()}


def _number(options: dict[str, str], key: str, env: str) -> float | None:
    """A setting of this call (the voice spec) or of .env; None = leave the voice's own setting."""
    raw = options.get(key) or os.environ.get(env, "")
    try:
        return float(raw.strip().replace(",", ".")) if raw.strip() else None
    except ValueError:
        return None


class ElevenLabsTTS(TTSClient):
    name = "elevenlabs"
    takes_context = True  # synthesize(..., previous_text=…): what was said just before

    def __init__(
        self,
        api_key: str,
        model: str = FAST_MODEL,
        voice: str = PREMADE_VOICE,  # the factory passes TTS_VOICE, else the house's French voice (factory.DEFAULT_TTS)
        language: str = "fr",
        http: httpx.AsyncClient | None = None,
    ):
        self.api_key, self.model, self.language, self.http = api_key, model, language, http
        self.voice, self.options = parse_voice(voice)  # TTS_VOICE may carry settings too
        self.voice = self.voice or PREMADE_VOICE
        self.last: tuple[str, str] | None = None  # (model, voice) of the last sentence really spoken (after any fallback)

    def performs_tags(self, voice: str | None = None) -> bool:
        """Does this voice (spec) speak with a model that acts audio tags? (the prompt only allows them then)"""
        return is_expressive(self.resolve(voice)[1])

    def resolve(self, voice: str | None) -> tuple[str, str, dict[str, str]]:
        """(voice id, model, options) for a voice spec of the session, on top of the defaults of .env."""
        asked, options = parse_voice(voice)
        options = {**self.options, **options}
        return asked or self.voice, options.get("model") or self.model, options

    def build_request(self, text: str, voice: str, model: str, options: dict[str, str] | None = None, previous_text: str | None = None) -> tuple[str, dict]:
        """The URL and the JSON body for one sentence."""
        options = options or {}
        stability, similarity = _number(options, "stability", "TTS_STABILITY"), _number(options, "similarity", "TTS_SIMILARITY")
        if is_expressive(model):
            body: dict = {"inputs": [{"text": text, "voice_id": voice}], "model_id": model, "language_code": self.language}
            if previous_text:
                body["previous_text"] = previous_text[-100:]  # the route's limit
            if settings := {k: v for k, v in (("stability", stability), ("similarity", similarity)) if v is not None}:
                body["settings"] = settings
            if effect := (options.get("effect") or os.environ.get("TTS_EFFECT", "")).strip():
                body["audio_effects"] = {"filter_preset_id": effect}
            return f"{API}/v1/text-to-dialogue/stream?output_format=mp3_44100_128", body
        body = {"text": strip_tags(text), "model_id": model}
        if "multilingual_v2" not in model:  # language_code is refused by eleven_multilingual_v2
            body["language_code"] = self.language
        if previous_text:
            body["previous_text"] = strip_tags(previous_text)[-300:]
        style, speed = _number(options, "style", "TTS_STYLE"), _number(options, "speed", "TTS_SPEED")
        if settings := {k: v for k, v in (("stability", stability), ("similarity_boost", similarity), ("style", style), ("speed", speed)) if v is not None}:
            body["voice_settings"] = settings
        return f"{API}/v1/text-to-speech/{voice}/stream?output_format=mp3_44100_128", body

    async def synthesize(self, text: str, voice: str | None = None, previous_text: str | None = None) -> TTSResult:
        voice_id, model, options = self.resolve(voice)
        asked = (model, voice_id)
        # What was asked, then the fast model with the same voice, then the premade voice: never silence.
        attempts = [_works[asked]] if asked in _works else list(dict.fromkeys([asked, (FAST_MODEL, voice_id), (FAST_MODEL, PREMADE_VOICE)]))
        for n, (m, v) in enumerate(attempts):
            url, body = self.build_request(text, v, m, options if (m, v) == asked else None, previous_text)
            try:
                res = await post_stream(self.http or http_client(), url, who="elevenlabs tts", headers={"xi-api-key": self.api_key}, json=body)
            except ProviderError as e:
                if n == len(attempts) - 1 or " 401" in str(e) or " 429" in str(e):  # a bad key or a quota is not fixed by another voice
                    raise
                print(f"[ai] ElevenLabs refuse {m} / {v} ({e}) ; essai suivant : {attempts[n + 1]}", flush=True)
                continue
            _works[asked] = self.last = (m, v)
            return TTSResult("audio/mpeg", body_chunks(res))
        raise ProviderError("elevenlabs tts: no voice answered")  # unreachable: the last attempt raises

    async def voices(self) -> list[dict]:
        """The voices of the account (GET /v1/voices), for the Voice page's chooser: id, name, labels, preview."""
        res = await (self.http or http_client()).get(f"{API}/v1/voices", headers={"xi-api-key": self.api_key}, timeout=10)
        res.raise_for_status()
        out = []
        for v in res.json().get("voices", []):
            labels = v.get("labels") or {}
            french = any((lang.get("language") or "").startswith("fr") for lang in v.get("verified_languages") or []) or labels.get("language") == "fr"
            out.append({"id": v["voice_id"], "name": v.get("name"), "category": v.get("category"), "french": french,
                        "labels": {k: labels[k] for k in ("gender", "age", "accent", "descriptive", "use_case", "language") if labels.get(k)},
                        "previewUrl": v.get("preview_url")})  # fmt: skip
        return sorted(out, key=lambda v: (not v["french"], v["name"] or ""))

    async def catalog(self) -> dict:
        """What the account can use besides voices: the speech models (GET /v1/models) and the audio effects of the
        expressive models (GET /v1/audio-effects/catalog). Best effort: an empty list when a route is refused."""
        http, headers, out = self.http or http_client(), {"xi-api-key": self.api_key}, {"models": [], "effects": {}}
        try:
            res = await http.get(f"{API}/v1/models", headers=headers, timeout=10)
            res.raise_for_status()
            out["models"] = [{"id": m["model_id"], "name": m.get("name"), "french": any(l.get("language_id") == "fr" for l in m.get("languages") or [])}
                             for m in res.json() if m.get("can_do_text_to_speech")]  # fmt: skip
        except Exception as e:
            out["modelsError"] = str(e)[:200]
        try:
            res = await http.get(f"{API}/v1/audio-effects/catalog", headers=headers, timeout=10)
            res.raise_for_status()
            out["effects"] = res.json()
        except Exception as e:
            out["effectsError"] = str(e)[:200]
        return out
