"""Session-local state and async jobs for Streamlit. Workers never call Streamlit APIs."""

import asyncio
from collections import deque
from dataclasses import dataclass, field
from queue import SimpleQueue
from time import perf_counter
from uuid import uuid4

from pydantic import SecretStr

from app.config import Settings
from app.core.cache import ContentCache
from app.core.privacy import mask_text
from app.core.telemetry import observe
from app.core.usage import LimitReached, SessionBudget
from app.family import Warning
from app.i18n import translate
from app.languages import MIXES, VOICES, Language, TranslationCode
from app.models.schemas import (
    DocumentRequest,
    ScamAnalysisResult,
    ShieldRequest,
    TelemetryMetric,
    TranscriptionRequest,
    TranslationResult,
)
from app.modules.drill import Difficulty, DrillSession, DrillTurnResult, process_turn
from app.modules.honeypot import Honeypot, review_message
from app.modules.shield import Shield, ShieldInputError
from app.prompts.personas import PersonaId
from app.prompts.scenarios import ScenarioId
from app.samples import SCAMMER, SMS, MediaSample, Mode, preview_transport
from app.services.sarvam_client import SarvamClient, SarvamError

Input = str | DocumentRequest | TranscriptionRequest


@dataclass(frozen=True)
class Event:
    """A display record with no user data."""

    mode: Mode
    name: str
    status: str
    ms: float
    attempts: int = 0


@dataclass
class Activity:
    """Pass metrics from one session's worker to its sidebar without global log handlers."""

    queue: SimpleQueue[Event] = field(default_factory=SimpleQueue)
    recent: deque[Event] = field(default_factory=lambda: deque(maxlen=40))
    calls: int = 0

    def publish(self, mode: Mode, metric: TelemetryMetric, *, offline: bool = False) -> None:
        """Queue only product metadata, with zero network attempts for previews."""
        self.queue.put(
            Event(
                mode,
                metric.product,
                "preview" if offline else metric.outcome,
                metric.latency_ms,
                0 if offline else metric.attempts,
            )
        )

    def drain(self) -> None:
        """Update the session's bounded display log on the script thread."""
        while not self.queue.empty():
            item = self.queue.get_nowait()
            self.recent.appendleft(item)
            self.calls += item.attempts


@dataclass
class View:
    """Keep independent conversations for each language and scenario or persona."""

    language: Language
    shield: ScamAnalysisResult | None = None
    translation: TranslationResult | None = None
    translation_error: str = ""
    silent: bool = False
    drill: DrillSession | None = None
    last_turn: DrillTurnResult | None = None
    agent: Honeypot | None = None
    sample: bool = False
    media_sample: MediaSample | None = None
    preview: bool = False
    error: str = ""
    limit: str = ""
    can_contribute: bool = False
    contributed: bool = False

    def clear_translation(self) -> None:
        """Discard any translation or failure tied to a previous result or recipient."""
        self.translation = None
        self.translation_error = ""


@dataclass(frozen=True)
class Review:
    """One pending submission bound to a particular tool, view and confirmation button."""

    mode: Mode
    view: View = field(repr=False)
    source: Input = field(repr=False)
    preview: str = field(repr=False, default="")
    token: str = field(default_factory=lambda: uuid4().hex)

    @classmethod
    def prepare(cls, mode: Mode, view: View, source: Input) -> "Review":
        """Keep original sender indicators only for the local Honeypot report."""
        if not isinstance(source, str):
            return cls(mode, view, source)
        preview = review_message(source) if mode == "honeypot" else mask_text(source).strip()
        if not preview.strip():
            raise ValueError("No readable message")
        return cls(mode, view, source if mode == "honeypot" else preview, preview)


class Workspace:
    """One browser session with sequential jobs and a bounded cache of successful calls."""

    def __init__(self, settings: Settings, budget: SessionBudget | None = None) -> None:
        """Retain no HTTP clients or Sarvam credentials between actions."""
        self.activity = Activity()
        self.budget = budget or SessionBudget(settings)
        self.cache = (
            ContentCache(max_bytes=settings.cache_max_bytes, ttl_seconds=settings.cache_ttl_seconds)
            if settings.enable_cache
            else None
        )
        self.views: dict[tuple[str, ...], View] = {}

    def clear(self) -> None:
        """Release conversations and cached responses without resetting the budget."""
        if self.cache is not None:
            self.cache.clear()
        self.views.clear()
        self.activity = Activity()

    def shield(self, language: Language) -> View:
        """Find the last result in the selected language."""
        return self.views.setdefault(("shield", language), View(language))

    def training(
        self, language: Language, scenario: ScenarioId, difficulty: Difficulty = "standard"
    ) -> View:
        """Keep progress separate for each language, scenario and difficulty."""
        view = self.views.setdefault(("drill", language, scenario, difficulty), View(language))
        if view.drill is None:
            view.drill = DrillSession(language=language, scenario=scenario, difficulty=difficulty)
        return view

    def counter(self, language: Language, persona: PersonaId) -> View:
        """Keep each persona's transcript and report isolated."""
        view = self.views.setdefault(("honeypot", language, persona), View(language))
        if view.agent is None:
            view.agent = Honeypot(language=language, persona=persona)
        return view

    async def translate_warning(
        self, view: View, settings: Settings, target: TranslationCode
    ) -> None:
        """Translate the category's stock description without rerunning or replacing Shield."""
        if view.shield is None:
            raise ValueError("No warning to translate.")
        request = Warning(view.shield.category, view.language).request(target)
        view.clear_translation()
        with observe(lambda metric: self.activity.publish("shield", metric)):
            async with (
                asyncio.timeout(15),
                SarvamClient(settings, cache=self.cache, budget=self.budget) as client,
            ):
                view.translation = await client.translate(request)

    async def run(
        self,
        mode: Mode,
        view: View,
        settings: Settings,
        value: Input | MediaSample | None = None,
    ) -> None:
        """Allow preview only for an omitted input or an explicit built-in fixture."""
        sample = value is None or isinstance(value, MediaSample)
        if isinstance(value, MediaSample) and mode != "shield":
            raise ValueError("Media samples belong to Shield.")
        source = value.source() if isinstance(value, MediaSample) else value
        if mode == "drill":
            if (
                view.drill is None
                or view.sample
                or (sample and (view.drill.history or view.drill.retrying))
            ):
                raise ValueError("Start a new drill before switching to or from a sample.")
            if sample:
                source = translate(view.language, f"sample_reply_{view.drill.scenario}")
        elif source is None:
            source = SMS if mode == "shield" else SCAMMER
        assert source is not None
        needs_voice = isinstance(source, TranscriptionRequest) or (
            mode != "honeypot" and not settings.mock_tts
        )
        preview = sample and (
            not settings.sarvam_api_key_llm
            or (needs_voice and not settings.sarvam_api_key_voice)
            or (isinstance(source, DocumentRequest) and not settings.sarvam_api_key_doc)
        )
        view.error = ""
        view.limit = ""
        if mode == "shield":
            view.shield = None
            view.clear_translation()
            view.sample = False
            view.media_sample = value if isinstance(value, MediaSample) else None
            view.preview = False
            view.can_contribute = False
            view.contributed = False

        async def perform(offline: bool) -> None:
            config = settings
            transport = None
            if offline:
                transport = preview_transport(
                    mode, view.language, scenario=view.drill.scenario if view.drill else None
                )
                # The isolated mock transport never opens sockets or uses live credentials.
                marker = SecretStr("local-preview")
                config = settings.model_copy(
                    update={
                        "sarvam_api_key_llm": marker,
                        "sarvam_api_key_voice": marker,
                        "sarvam_api_key_doc": marker,
                        "mock_tts": True,
                        "enable_cache": False,
                    }
                )
            started = perf_counter()
            observed = False
            classified = False

            def record(metric: TelemetryMetric) -> None:
                nonlocal observed, classified
                observed = True
                if metric.product == "sarvam-prism" and metric.outcome == "success":
                    classified = True
                self.activity.publish(mode, metric, offline=offline)

            with observe(record):
                async with SarvamClient(
                    config,
                    cache=self.cache,
                    transport=transport,
                    budget=None if offline else self.budget,
                ) as client:
                    if mode == "shield":
                        request = ShieldRequest(
                            source=source,
                            language_code=VOICES[view.language],
                            mix_english=view.language in MIXES,
                        )
                        view.shield = await Shield(client).analyze(request)
                        view.can_contribute = (
                            not sample
                            and source != SMS
                            and source != mask_text(SMS)
                            and classified
                            and view.shield.category != "safe"
                            and view.shield.review_reason is None
                        )
                        view.silent = config.mock_tts
                        if not observed:
                            # A full-result hit bypasses every individual model endpoint.
                            self.activity.queue.put(
                                Event(
                                    mode,
                                    "Shield result",
                                    "cache_hit",
                                    (perf_counter() - started) * 1000,
                                )
                            )
                    elif mode == "drill":
                        assert view.drill is not None and not isinstance(source, DocumentRequest)
                        view.last_turn = await process_turn(view.drill, source, client)
                    else:
                        assert view.agent is not None and isinstance(source, str)
                        await view.agent.process_turn(source, client)
            view.preview = offline
            view.sample = sample

        if not sample or preview:
            await perform(preview)
            return
        try:
            async with asyncio.timeout(15 if isinstance(value, MediaSample) else 7):
                await perform(False)
        except LimitReached as exc:
            view.limit = exc.reason
            await perform(True)
        except (TimeoutError, SarvamError, ShieldInputError):
            await perform(True)
