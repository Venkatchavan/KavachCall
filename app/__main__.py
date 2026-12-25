"""Run a local startup check with no billable API calls."""

import asyncio
import logging

from pydantic import ValidationError

from app.config import Settings
from app.models.schemas import SpeechRequest
from app.services.sarvam_client import SarvamClient


async def main() -> None:
    """Validate configuration, open the pool, and exercise mock TTS if enabled."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        settings = Settings()
    except ValidationError as exc:
        fields = ", ".join(str(error["loc"][0]) for error in exc.errors() if error["loc"])
        raise SystemExit(f"Invalid configuration. Check {fields or 'your environment'}.") from None

    async with SarvamClient(settings) as client:
        if settings.mock_tts:
            speech = await client.text_to_speech(SpeechRequest(text="नमस्ते", language_code="hi-IN"))
            print(f"Mock TTS generated {len(speech.audio)} bytes of silent WAV audio.")
        else:
            print("Live TTS is enabled. Skipping synthesis during the offline check.")
    cache = "enabled" if settings.enable_cache else "disabled"
    print(f"kavach-ai startup check passed. Cache {cache}. No live API calls made.")


if __name__ == "__main__":
    asyncio.run(main())
