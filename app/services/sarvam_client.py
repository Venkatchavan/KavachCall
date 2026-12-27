"""Async Sarvam adapter with per-product credentials and a shared HTTP pool."""

import asyncio
import io
import logging
import wave
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import perf_counter
from types import TracebackType
from typing import Self, TypeVar
from uuid import uuid4

import httpx
from pydantic import ValidationError
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaValue
from pydantic_core import core_schema
from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from app.config import Settings
from app.core.cache import ContentCache, content_hash
from app.core.security import Event, record
from app.core.telemetry import measure
from app.core.usage import LimitReached, SessionBudget
from app.models.schemas import (
    ChatRequest,
    ChatResult,
    ChoiceAnswer,
    ChoiceQuestion,
    DocumentRequest,
    DocumentResult,
    PrismRequest,
    PrismResult,
    Product,
    SpeechRequest,
    SpeechResult,
    StrictModel,
    TranscriptionRequest,
    TranscriptionResult,
    TranslationRequest,
    TranslationResult,
)
from app.services import _responses as wire

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Endpoint:
    """A credential and telemetry category paired with a static API path."""

    product: Product
    path: str


_CHAT = _Endpoint("sarvam-105b", "/v2/chat/completions")
_PRISM = _Endpoint("sarvam-prism", "/v2/systemone")
_STT = _Endpoint("saaras:v4", "/speech-to-text")
_TTS = _Endpoint("bulbul:v4-flash", "/text-to-speech")
_TRANSLATE = _Endpoint("sarvam-translate:v1", "/translate")
_PARSE = _Endpoint("document-ai", "/doc-ai/v1/job/parse")
_STATUS = _Endpoint("document-ai", "/doc-ai/v1/job/{job_id}/status")
_RESULTS = _Endpoint("document-ai", "/doc-ai/v1/job/{job_id}/results")

_BACKOFF = wait_exponential_jitter(multiplier=0.5, max=8, jitter=0.25)
ResultT = TypeVar("ResultT", bound=StrictModel)
EnvelopeT = TypeVar("EnvelopeT", bound=wire.Envelope)


class _SarvamSchema(GenerateJsonSchema):
    """Keep the application's nonblank-text regex out of Sarvam's JSON grammar."""

    def str_schema(self, schema: core_schema.StringSchema) -> JsonSchemaValue:
        """Sarvam rejects the nonspace pattern with HTTP 400. Pydantic enforces it locally."""
        result = super().str_schema(schema)
        if result.get("pattern") == r"\S":
            del result["pattern"]
        return result


class SarvamError(Exception):
    """Safe fallback message with optional HTTP status for application handlers."""

    def __init__(self, product: Product, message: str, status_code: int | None = None) -> None:
        """Keep diagnostics free of raw requests, response bodies, and credentials."""
        super().__init__(message)
        self.product = product
        self.status_code = status_code


def _retryable(error: BaseException) -> bool:
    """Limit automatic retries to rate limits and server errors."""
    if not isinstance(error, httpx.HTTPStatusError):
        return False
    status = error.response.status_code
    return status == 429 or 500 <= status < 600


def _http_error(product: Product, status: int) -> SarvamError:
    """Map an upstream status to a user-facing recovery message."""
    if status == 429:
        message = "Sarvam is rate limited. Please try again later."
    elif status >= 500:
        message = "Sarvam is temporarily unavailable. Please try again later."
    elif status in (401, 403):
        message = "Sarvam authentication failed. Check the configured API key."
    elif status == 402:
        message = "Sarvam credits are unavailable. Check your account balance."
    else:
        message = "Sarvam could not process this request. Check the input and try again."
    return SarvamError(product, message, status)


def _silent_wav() -> bytes:
    """Create 100 ms of mono PCM silence for offline TTS consumers."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        audio.writeframes(bytes(3200))
    return buffer.getvalue()


class SarvamClient:
    """Use one client per application event loop, preferably with `async with`.

    All live methods raise SarvamError with a safe message on provider failures.
    No user input or credential is included in telemetry.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        cache: ContentCache | None = None,
        budget: SessionBudget | None = None,
    ) -> None:
        """Configure the pool, credentials, and optional cache.

        Args:
            settings: Validated environment configuration.
            transport: Optional HTTP transport for testing without network access.
            cache: Optional caller-owned cache for sequential clients in one user session.
            budget: Host and session limits for the public app. Omit for local transports.
        """
        self._settings = settings
        self._budget = budget
        self._http = httpx.AsyncClient(
            base_url="https://api.sarvam.ai",
            timeout=httpx.Timeout(65.0, connect=5.0, pool=5.0),
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            follow_redirects=False,
            transport=transport,
        )
        self._owns_cache = cache is None
        self._cache = cache if settings.enable_cache else None
        if settings.enable_cache and self._cache is None:
            self._cache = ContentCache(
                max_bytes=settings.cache_max_bytes, ttl_seconds=settings.cache_ttl_seconds
            )

    async def __aenter__(self) -> Self:
        """Enter the lifetime of this client's pool."""
        await self._http.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Release sockets and cached responses on every exit path."""
        await self.aclose()

    async def aclose(self) -> None:
        """Release resources for callers managing the lifetime explicitly."""
        if self._owns_cache and self._cache is not None:
            self._cache.clear()
        await self._http.aclose()

    @property
    def cache(self) -> ContentCache | None:
        """Share the client's cache budget and lifetime with composite operations."""
        return self._cache

    @property
    def mock_tts(self) -> bool:
        """Distinguish silent previews from synthesized audio in composite cache keys."""
        return self._settings.mock_tts

    def _api_key(self, product: Product) -> str:
        """Resolve a key only for the requested product."""
        if product in ("sarvam-105b", "sarvam-prism", "sarvam-translate:v1"):
            key, name = self._settings.sarvam_api_key_llm, "SARVAM_API_KEY_LLM"
        elif product in ("saaras:v4", "bulbul:v4-flash"):
            key, name = self._settings.sarvam_api_key_voice, "SARVAM_API_KEY_VOICE"
        else:
            key, name = self._settings.sarvam_api_key_doc, "SARVAM_API_KEY_DOC"
        if key is None:
            raise SarvamError(product, f"Set {name} to use {product}.")
        return key.get_secret_value()

    async def _cached(
        self,
        endpoint: _Endpoint,
        request: StrictModel,
        result_type: type[ResultT],
        create: Callable[[], Awaitable[ResultT]],
        *,
        options: dict[str, object] | None = None,
    ) -> ResultT:
        """Cache complete, validated operations, never intermediate job statuses."""
        if self._cache is None:
            return await create()
        started = perf_counter()
        content = b""
        if isinstance(request, TranscriptionRequest):
            content = request.audio
        elif isinstance(request, DocumentRequest):
            content = request.document
        parameters = request.model_dump(mode="json", exclude={"audio", "document"})
        if options:
            parameters.update(options)
        key = content_hash(endpoint.product, parameters, content)
        result, hit = await self._cache.get_or_create(key, result_type, create)
        if hit:
            with measure(endpoint.product, endpoint.path, started=started) as metric:
                metric.outcome = "cache_hit"
        return result

    async def _request(
        self,
        endpoint: _Endpoint,
        schema: type[EnvelopeT],
        *,
        payload: dict[str, object] | None = None,
        form: dict[str, str] | None = None,
        file: tuple[str, bytes, str] | None = None,
        job_id: str | None = None,
    ) -> EnvelopeT:
        """Retry one HTTP operation and validate its response before recording usage."""
        product = endpoint.product
        with measure(product, endpoint.path) as metric:
            headers = {"api-subscription-key": self._api_key(product)}
            if endpoint == _PARSE:
                # Reuse this value on each attempt so a lost response cannot duplicate a job.
                headers["Idempotency-Key"] = str(uuid4())
            path = endpoint.path.format(job_id=job_id)

            async def send() -> httpx.Response:
                if self._budget is not None:
                    await asyncio.to_thread(self._budget.authorize, billable=job_id is None)
                metric.attempts += 1
                metric.status_code = None
                response = await self._http.request(
                    "GET" if job_id is not None else "POST",
                    path,
                    headers=headers,
                    json=payload,
                    data=form,
                    files={"file": file} if file else None,
                )
                metric.status_code = response.status_code
                return response.raise_for_status()

            retry = AsyncRetrying(
                retry=retry_if_exception(_retryable),
                wait=_BACKOFF,
                stop=stop_after_attempt(3),
                reraise=True,
            )
            try:
                response: httpx.Response = await retry(send)
                result = schema.model_validate_json(response.content)
            except LimitReached as exc:
                if exc.reason != "storage":
                    record(Event.LIMIT)
                raise
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (401, 403):
                    record(Event.KEY_REJECTED)
                raise _http_error(product, exc.response.status_code) from None
            except httpx.RequestError:
                raise SarvamError(
                    product, "Could not reach Sarvam. Please try again later."
                ) from None
            except ValidationError:
                raise SarvamError(
                    product, "Sarvam returned an invalid response. Please retry."
                ) from None

            if isinstance(result, wire.Completion):
                metric.input_tokens = result.usage.prompt_tokens
                metric.output_tokens = result.usage.completion_tokens
            elif isinstance(result, wire.Decisions):
                metric.input_tokens = result.usage.input_tokens
                metric.output_tokens = result.usage.output_tokens
            elif isinstance(result, wire.Transcript):
                metric.output_characters = len(result.transcript)
            elif isinstance(result, wire.Translation) and payload is not None:
                metric.input_characters = len(str(payload["input"]))
                metric.output_characters = len(result.translated_text)
            elif isinstance(result, wire.Synthesis) and payload is not None:
                metric.input_characters = len(str(payload["text"]))
            elif isinstance(result, wire.Job) and result.status not in ("pending", "running"):
                if result.usage:
                    metric.pages_processed = result.usage.pages_processed
            elif isinstance(result, wire.ParsedDocument):
                metric.output_characters = sum(
                    len(block.text) for page in result.pages for block in page.blocks
                )
            return result

    async def chat(self, request: ChatRequest) -> ChatResult:
        """Generate a text reply with Sarvam 105B.

        Args:
            request: Ordered chat history and an output token limit.

        Returns:
            Text from the first assistant message.

        Raises:
            SarvamError: If authentication, generation, or response validation fails.
        """

        async def create() -> ChatResult:
            data = {"model": _CHAT.product, **request.model_dump(mode="json")}
            reply = await self._request(_CHAT, wire.Completion, payload=data)
            return ChatResult(text=reply.text)

        return await self._cached(_CHAT, request, ChatResult, create)

    async def chat_json(
        self,
        request: ChatRequest,
        schema: type[ResultT],
        *,
        validation_context: dict[str, str] | None = None,
        retry_instruction: str | None = None,
    ) -> ResultT:
        """Request schema-constrained JSON and cache only validated responses.

        Args:
            request: Chat messages and generation budget.
            schema: Strict Pydantic contract for the assistant's JSON object.
            validation_context: Local constraints for Pydantic, excluded from the HTTP body.
            retry_instruction: Optional system reminder for one rejected model response.

        Returns:
            An instance of the requested schema.

        Raises:
            SarvamError: If generation fails or the output violates the contract.
        """
        options: dict[str, object] = {
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(schema_generator=_SarvamSchema),
                },
            }
        }

        async def create() -> ResultT:
            data = {"model": _CHAT.product, **request.model_dump(mode="json"), **options}
            for attempt in range(2):
                reply = await self._request(_CHAT, wire.Completion, payload=data)
                try:
                    return schema.model_validate_json(reply.text, context=validation_context)
                except ValidationError:
                    if attempt or not retry_instruction:
                        break
                    # Use a fixed instruction. Never send a rejected answer back to the model.
                    messages = [message.model_dump(mode="json") for message in request.messages]
                    if messages[0]["role"] == "system":
                        messages[0]["content"] += "\n" + retry_instruction
                    else:
                        messages.insert(0, {"role": "system", "content": retry_instruction})
                    data["messages"] = messages
            raise SarvamError(_CHAT.product, "Invalid structured response. Please retry.")

        cache_options = {
            **options,
            "validation_context": validation_context,
            "retry_instruction": retry_instruction,
        }
        return await self._cached(_CHAT, request, schema, create, options=cache_options)

    async def decide(self, request: PrismRequest) -> PrismResult:
        """Evaluate named binary, choice, and ordered-scale questions with Prism.

        Args:
            request: Input text and the questions to ask about it.

        Returns:
            Typed answers keyed by the original question IDs.

        Raises:
            SarvamError: If the call fails or the answers do not match the questions.
        """

        async def create() -> PrismResult:
            data = {"model": _PRISM.product, **request.model_dump(mode="json")}
            reply = await self._request(_PRISM, wire.Decisions, payload=data)
            if reply.answers.keys() != request.questions.keys() or any(
                answer.type != request.questions[key].type for key, answer in reply.answers.items()
            ):
                raise SarvamError(
                    _PRISM.product, "Sarvam returned inconsistent answers. Please retry."
                )
            for key, answer in reply.answers.items():
                question = request.questions[key]
                if isinstance(answer, ChoiceAnswer) and isinstance(question, ChoiceQuestion):
                    if answer.choice not in question.criteria or (
                        answer.probabilities.keys() != question.criteria.keys()
                    ):
                        raise SarvamError(
                            _PRISM.product, "Unexpected decision options. Please retry."
                        )
            return PrismResult(answers=reply.answers)

        return await self._cached(_PRISM, request, PrismResult, create)

    async def speech_to_text(
        self, request: TranscriptionRequest, *, cache: bool = True
    ) -> TranscriptionResult:
        """Transcribe a short audio clip with Saaras v4.

        Args:
            request: Up to 30 seconds of encoded audio and transcription options.
            cache: Disable for replies that could contain confidential values.

        Returns:
            The transcript and language code, if detected.

        Raises:
            SarvamError: If the clip cannot be transcribed or the response is invalid.
        """

        async def create() -> TranscriptionResult:
            # WhatsApp .opus files contain Opus frames in an Ogg container.
            fmt = "ogg" if request.audio_format == "opus" else request.audio_format
            mime = {"mp3": "audio/mpeg", "m4a": "audio/mp4"}.get(fmt, f"audio/{fmt}")
            form: dict[str, str] = {"model": _STT.product, "mode": request.mode}
            if request.language_code is not None:
                form["language_code"] = request.language_code
            reply = await self._request(
                _STT, wire.Transcript, form=form, file=(f"clip.{fmt}", request.audio, mime)
            )
            return TranscriptionResult(
                transcript=reply.transcript, language_code=reply.language_code
            )

        if not cache:
            return await create()
        return await self._cached(_STT, request, TranscriptionResult, create)

    async def translate(self, request: TranslationRequest) -> TranslationResult:
        """Translate a warning, caching by model, text and both language codes."""

        async def create() -> TranslationResult:
            data = {"model": _TRANSLATE.product, "mode": "formal", **request.model_dump()}
            reply = await self._request(_TRANSLATE, wire.Translation, payload=data)
            if reply.source_language_code != request.source_language_code:
                raise SarvamError(_TRANSLATE.product, "Unexpected translation language.")
            try:
                return TranslationResult(
                    translated_text=reply.translated_text.strip(),
                    target_language_code=request.target_language_code,
                )
            except ValidationError:
                raise SarvamError(_TRANSLATE.product, "Invalid warning translation.") from None

        return await self._cached(_TRANSLATE, request, TranslationResult, create)

    async def text_to_speech(self, request: SpeechRequest) -> SpeechResult:
        """Synthesize a WAV with Bulbul v4 Flash or return marked offline silence.

        Args:
            request: Text, a supported language code, and the speaker persona.

        Returns:
            Decoded WAV bytes and a flag indicating whether mock mode was used.

        Raises:
            SarvamError: If live synthesis fails or returns malformed data.
        """
        if self._settings.mock_tts:
            with measure(_TTS.product, _TTS.path) as metric:
                logger.info("MOCK_TTS active")
                metric.outcome = "mock"
                return SpeechResult(audio=_silent_wav(), mocked=True)

        async def create() -> SpeechResult:
            data = {"model": _TTS.product, "output_audio_codec": "wav", **request.model_dump()}
            reply = await self._request(_TTS, wire.Synthesis, payload=data)
            return SpeechResult(audio=reply.audio, mocked=False)

        return await self._cached(_TTS, request, SpeechResult, create)

    async def parse_document(
        self, request: DocumentRequest, *, cache: bool = True
    ) -> DocumentResult:
        """Submit one file, wait for a terminal status, and return ordered OCR text.

        Args:
            request: A PDF or image and an optional document language.
            cache: Disable when OCR text may include private information.

        Returns:
            A result explicitly marked completed or partially completed.

        Raises:
            SarvamError: If submission, polling, or result retrieval fails.
        """

        async def create() -> DocumentResult:
            fmt = request.file_format
            mime = "application/pdf" if fmt == "pdf" else f"image/{fmt}"
            form = {"output_format": "json"}
            if request.language is not None:
                form["language"] = request.language
            job = await self._request(
                _PARSE, wire.Job, form=form, file=(f"document.{fmt}", request.document, mime)
            )
            job_id = job.job_id
            try:
                async with asyncio.timeout(self._settings.document_timeout_seconds):
                    while job.status in ("pending", "running"):
                        await asyncio.sleep(self._settings.document_poll_seconds)
                        job = await self._request(_STATUS, wire.Job, job_id=job_id)
                        if job.job_id != job_id:
                            raise SarvamError(
                                _PARSE.product, "Unexpected document job. Please retry."
                            )
            except TimeoutError:
                raise SarvamError(
                    _PARSE.product, "Document processing timed out. Try again later."
                ) from None

            if job.status in ("failed", "rejected"):
                raise SarvamError(_PARSE.product, "Document processing failed. Check the file.")
            reply = await self._request(_RESULTS, wire.ParsedDocument, job_id=job_id)
            if reply.job_id != job_id or reply.status != job.status:
                raise SarvamError(_PARSE.product, "Unexpected document results. Please retry.")
            pages = sorted(reply.pages, key=lambda page: page.page_num)
            return DocumentResult(
                job_id=job_id, status=reply.status, pages=[page.to_page() for page in pages]
            )

        if not cache:
            return await create()
        return await self._cached(_PARSE, request, DocumentResult, create)
