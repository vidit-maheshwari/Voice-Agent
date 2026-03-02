"""
groq_service.py — Groq API integration for Speech-to-Text (Whisper) and LLM chat.

Fix note:
  groq<0.12 raised non-standard exception types that caused `issubclass() arg 1
  must be a class` inside tenacity's retry_if_exception_type predicate.
  We now use manual async retry loops with plain try/except — no tenacity on
  the retry predicate, avoiding the bug entirely.
"""
import io
import asyncio
import structlog
from groq import AsyncGroq
from app.config import settings

log = structlog.get_logger()

# Single shared async client — reused across all requests
_groq_client = AsyncGroq(api_key=settings.GROQ_API_KEY)

_MAX_RETRIES = 3
_RETRY_DELAYS = [1, 2, 4]   # seconds between retries (exponential backoff)


class GroqSTTError(Exception):
    """Raised when Whisper transcription fails after all retries."""


class GroqLLMError(Exception):
    """Raised when LLM structured parsing fails after all retries."""


async def transcribe_audio(audio_bytes: bytes, filename: str = "audio.webm") -> str:
    """
    Send raw audio bytes to Groq Whisper for transcription.
    Manual retry loop with exponential backoff — avoids tenacity/groq SDK bug.
    """
    last_exc = None
    for attempt in range(_MAX_RETRIES):
        try:
            if not audio_bytes:
                raise GroqSTTError("Audio data is empty")

            log.info("Sending audio to Groq Whisper STT",
                     attempt=attempt + 1, bytes=len(audio_bytes))

            # Groq SDK expects a tuple: (filename, file_like_object, content_type)
            # Using a fixed name "speech.webm" clarifies the format to Groq's server.
            audio_tuple = ("speech.webm", io.BytesIO(audio_bytes), "audio/webm")

            response = await _groq_client.audio.transcriptions.create(
                model=settings.GROQ_STT_MODEL,
                file=audio_tuple,
                response_format="text",
                language="en",
            )

            # response is a plain string when response_format="text"
            transcript = str(response).strip()
            log.info("STT transcription successful", transcript=transcript[:100])
            return transcript

        except Exception as exc:
            last_exc = exc
            # Don't retry on 400 Bad Request — it's a format issue, not transient
            err_str = str(exc)
            if "400" in err_str or "invalid_request_error" in err_str:
                log.error("Groq STT rejected audio format (400) — not retrying",
                          error=err_str, bytes=len(audio_bytes))
                break
            log.warning("Groq STT attempt failed",
                        attempt=attempt + 1, error=err_str)
            if attempt < _MAX_RETRIES - 1:
                await asyncio.sleep(_RETRY_DELAYS[attempt])

    log.error("Groq STT failed after all retries", error=str(last_exc))
    raise GroqSTTError(f"Speech-to-text failed: {last_exc}") from last_exc


async def call_llm_parser(system_prompt: str, user_transcript: str) -> str:
    """
    Send transcript to Groq LLM with the strict prompt engineering spec.
    Manual retry loop with exponential backoff.
    """
    last_exc = None
    for attempt in range(_MAX_RETRIES):
        try:
            log.info("Calling Groq LLM",
                     model=settings.GROQ_LLM_MODEL,
                     attempt=attempt + 1,
                     transcript=user_transcript[:80])

            response = await _groq_client.chat.completions.create(
                model=settings.GROQ_LLM_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_transcript},
                ],
                temperature=0,      # Deterministic — critical for structured JSON
                max_tokens=512,
                top_p=1,
                stream=False,
            )
            raw = response.choices[0].message.content.strip()
            log.info("LLM response received", raw=raw[:200])
            return raw

        except Exception as exc:
            last_exc = exc
            err_str = str(exc)
            # Don't retry on 400 errors (decommissioned model, bad request)
            if "400" in err_str or "invalid_request_error" in err_str or "model_decommissioned" in err_str:
                log.error("Groq LLM 400 error — not retrying", error=err_str)
                break
            log.warning("Groq LLM attempt failed",
                        attempt=attempt + 1, error=err_str)
            if attempt < _MAX_RETRIES - 1:
                await asyncio.sleep(_RETRY_DELAYS[attempt])

    log.error("Groq LLM failed after all retries", error=str(last_exc))
    raise GroqLLMError(f"LLM parsing failed: {last_exc}") from last_exc
