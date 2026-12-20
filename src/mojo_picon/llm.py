"""Single access point to the models: provider.get(role) (ADR-20).

The AI gateway is LiteLLM (ADR-04): Gemini on Vertex AI (EU endpoint) first and, if a call fails or
times out, the fallback models in order on the same EU endpoint (another Gemini, then Claude Haiku).
LLM_GATEWAY=direct calls Gemini without LiteLLM, as before. Each role uses GEMINI_MODEL unless MODEL_<ROLE>
gives it another model (config.Settings.model_for). Tests inject a provider with fake models.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage


class Role(StrEnum):
    COACH = "coach"
    PLANNER = "planner"
    GUARDIAN = "guardian"
    VISION = "vision"
    VIDEO = "video"  # watches a YouTube recipe video (ADR-28): Gemini only, no other family can


# Low temperature where the output feeds code (planner, guardian, vision, video).
TEMPERATURES = {Role.COACH: 0.4, Role.PLANNER: 0.2, Role.GUARDIAN: 0.0, Role.VISION: 0.0, Role.VIDEO: 0.0}
# Gemini counts its reasoning tokens inside this limit: on 2026-10-16 the planner used 1400-1960
# of 2048 tokens reasoning and half of its plans arrived cut (MAX_TOKENS). The limit only stops
# a runaway answer; tokens are billed as used either way.
MAX_OUTPUT_TOKENS = {Role.COACH: 4096, Role.PLANNER: 8192, Role.GUARDIAN: 1024, Role.VISION: 4096, Role.VIDEO: 4096}
# Nothing without a limit (Principles): a slow endpoint fails the call instead of hanging the turn.
# Seen on 2026-10-14: the EU endpoint took 60-130 s per call, or never answered.
# A video of up to 30 minutes takes longer to process than a photo.
TIMEOUT_SECONDS = {Role.COACH: 45, Role.PLANNER: 60, Role.GUARDIAN: 20, Role.VISION: 45, Role.VIDEO: 120}
MAX_RETRIES = 1
# Reasoning tokens are billed as output (14 Oct: ~2/3 of the day's output tokens). Only where the task
# needs little reasoning: the guardian classifies. Roles not listed keep the model's default.
THINKING = {Role.GUARDIAN: "low"}
# Roles whose input only Gemini understands: their fallback chain keeps only Gemini models. Claude
# cannot open a YouTube link, and answering without the video would invent a recipe.
GEMINI_ONLY = {Role.VIDEO}


def accepts_temperature(model: str) -> bool:
    """Whether a LiteLLM model ("vertex_ai/gemini-3.8-flash") takes a temperature.

    Since LiteLLM 1.112, Gemini 3.5 Flash-Lite and 3.8 Flash reject it (UnsupportedParamsError):
    their sampling is set by the provider. Sending it made every guardian call fail, and the
    evaluation gate on develop failed on 2026-12-11 (atq-12 not referred). Where it is not
    accepted it is not sent; the other parameters stay. Dropping parameters silently for every
    model (`drop_params`) would hide the next one that changes.
    """
    import litellm

    provider, _, name = model.partition("/")
    return "temperature" in (litellm.get_supported_openai_params(model=name, custom_llm_provider=provider) or [])


def thinking_config(model: str, level: str) -> dict:
    """Thinking settings for the model family: Gemini 3 takes a level; Gemini 2.5 rejects levels and
    takes a token budget (0 turns thinking off on Flash)."""
    if model.startswith("gemini-2"):
        return {"thinking_budget": 0 if level == "low" else -1}  # -1: dynamic, the model decides
    return {"thinking_level": level}


class ModelProvider(Protocol):
    def get(self, role: Role) -> BaseChatModel: ...


class SafetyBlockedError(Exception):
    """Gemini blocked the input or the output: there is no error, just an empty answer with a reason."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class GeminiProvider:
    """Gemini on Vertex AI (Application Default Credentials).

    Defaults (config.Settings): the Vertex AI EU multi-region endpoint, for data residency in the
    EU (Principles #8). Checked on 2026-10-12: gemini-3.8-flash is served there and on
    "global"/us-central1, but not on the europe-west1 or europe-west4 regional endpoints.
    """

    def __init__(self, project: str, location: str, endpoint: str, model: str, role_models: dict | None = None):
        self._project = project
        self._location = location
        self._endpoint = endpoint
        self._model = model
        self._role_models = role_models or {}
        self._cache: dict[Role, BaseChatModel] = {}

    @classmethod
    def from_settings(cls, settings) -> GeminiProvider:
        return cls(
            settings.gcp_project_id,
            settings.vertex_location,
            settings.vertex_endpoint,
            settings.gemini_model,
            settings.role_models,
        )

    def get(self, role: Role) -> BaseChatModel:
        if role not in self._cache:
            from langchain_google_genai import ChatGoogleGenerativeAI

            model = self._role_models.get(role.value, self._model)
            self._cache[role] = ChatGoogleGenerativeAI(
                model=model,
                vertexai=True,
                project=self._project,
                location=self._location,
                base_url=self._endpoint,
                temperature=TEMPERATURES[role],
                max_output_tokens=MAX_OUTPUT_TOKENS[role],
                timeout=TIMEOUT_SECONDS[role],
                max_retries=MAX_RETRIES,
                **({"thinking_config": thinking_config(model, THINKING[role])} if role in THINKING else {}),
            )
        return self._cache[role]


def gemini_embeddings(settings):
    """gemini-embedding-2 on the Vertex AI EU endpoint (RAG; ADR-04), whatever the chat model's region."""
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model,
        vertexai=True,
        project=settings.gcp_project_id,
        location=settings.embedding_location,
        base_url=settings.embedding_endpoint,
        request_options={"timeout": 20},
    )


class LiteLLMProvider:
    """LiteLLM Router per role: Gemini first, then the fallback models in order (ADR-04, AI gateway).

    All on Vertex AI with the same credentials (ADC) and the EU multi-region endpoint, so the data
    stays in the EU whichever model answers (Principles #8). Each model has its own quota, so another
    Gemini covers the frequent 429 of the shared quota; another family (Claude) also covers a Gemini
    outage. Without fallback models it is Gemini alone through LiteLLM. A role with its own model
    (MODEL_<ROLE>) keeps the same chain, without the fallback that is already its model.
    """

    def __init__(
        self,
        project: str,
        location: str,
        endpoint: str,
        model: str,
        fallback_models: list[str],
        fallback_location: str,
        role_models: dict | None = None,
    ):
        self._project = project
        self._location = location
        self._endpoint = endpoint
        self._model = model
        self._role_models = role_models or {}
        self._fallback_models = fallback_models
        self._fallback_location = fallback_location
        self._cache: dict[Role, BaseChatModel] = {}

    def _target(self, model: str, location: str) -> dict:
        target = {"model": f"vertex_ai/{model}", "vertex_location": location}
        if model.startswith("gemini") and location == "eu":
            target["api_base"] = self._endpoint  # the EU multi-region endpoint, as GeminiProvider uses
        return target

    @classmethod
    def from_settings(cls, settings) -> LiteLLMProvider:
        return cls(
            settings.gcp_project_id,
            settings.vertex_location,
            settings.vertex_endpoint,
            settings.gemini_model,
            settings.fallback_models,
            settings.fallback_location,
            settings.role_models,
        )

    def _params(self, target: dict, role: Role) -> dict:
        params = {
            **target,
            "vertex_project": self._project,
            "max_tokens": MAX_OUTPUT_TOKENS[role],
            "timeout": TIMEOUT_SECONDS[role],
        }
        if accepts_temperature(target["model"]):
            params["temperature"] = TEMPERATURES[role]
        # Gemini 3 takes a thinking level; Claude would think (and bill) with it, so it answers without
        if role in THINKING and target["model"].startswith("vertex_ai/gemini"):
            params["reasoning_effort"] = THINKING[role]
        return params

    def get(self, role: Role) -> BaseChatModel:
        if role not in self._cache:
            import litellm
            from langchain_litellm import ChatLiteLLMRouter
            from litellm import Router

            litellm.telemetry = False
            litellm.suppress_debug_info = True
            model = self._role_models.get(role.value, self._model)
            primary = self._target(model, self._location)
            fallbacks_for_role = [m for m in self._fallback_models if m != model]
            if role in GEMINI_ONLY:
                fallbacks_for_role = [m for m in fallbacks_for_role if m.startswith("gemini")]
            chain = [self._target(m, self._fallback_location) for m in fallbacks_for_role]
            deployments = [{"model_name": role.value, "litellm_params": self._params(primary, role)}]
            names = [f"{role.value}-fallback-{i}" for i in range(1, len(chain) + 1)]
            for name, target in zip(names, chain, strict=True):
                deployments.append({"model_name": name, "litellm_params": self._params(target, role)})
            fallbacks = [{role.value: names}] if names else []
            router = Router(model_list=deployments, fallbacks=fallbacks, num_retries=MAX_RETRIES)
            self._cache[role] = ChatLiteLLMRouter(router=router, model_name=role.value)
        return self._cache[role]


def youtube_part(models: ModelProvider, url: str, max_seconds: int, fps: float) -> dict:
    """A message part with a public YouTube video, as each gateway passes it to Gemini, which fetches
    the video itself: our servers never download it. Only its first `max_seconds` are watched, `fps`
    frames per second at low resolution (the frames matter less than what is said). Checked offline on
    2026-12-20: LangChain's Gemini client takes a "media" part and LiteLLM a "file" part; neither takes
    the other's; both pass the clip and the frame rate on to Gemini as video_metadata."""
    clip = {"start_offset": "0s", "end_offset": f"{max_seconds}s", "fps": fps}
    if isinstance(models, GeminiProvider):
        return {"type": "media", "file_uri": url, "mime_type": "video/mp4", "video_metadata": clip}
    return {"type": "file", "file": {"file_id": url, "format": "video/mp4", "detail": "low", "video_metadata": clip}}


def warm_up(models: ModelProvider) -> None:
    """Build the guardian's and the Coach's models after startup. The first message after a cold start
    no longer waits for the model gateway's imports (LiteLLM and its LangChain adapter: about 13 s on one
    vCPU); no model is called."""
    for role in (Role.GUARDIAN, Role.COACH):
        models.get(role)


def model_provider(settings) -> ModelProvider:
    """The provider the app uses: the LiteLLM gateway, or Gemini directly (LLM_GATEWAY=direct)."""
    if settings.llm_gateway == "direct":
        return GeminiProvider.from_settings(settings)
    return LiteLLMProvider.from_settings(settings)


def ensure_not_blocked(message: AIMessage) -> AIMessage:
    """Raise SafetyBlockedError if Gemini's safety filters blocked this call (Guardrails spec)."""
    metadata = message.response_metadata or {}
    finish_reason = str(metadata.get("finish_reason", "")).upper()
    feedback = metadata.get("prompt_feedback") or {}
    block_reason = feedback.get("block_reason") if isinstance(feedback, dict) else None
    if block_reason and str(block_reason).upper() not in ("0", "BLOCK_REASON_UNSPECIFIED"):
        raise SafetyBlockedError(f"input blocked: {block_reason}")
    # LiteLLM reports Gemini's SAFETY as the OpenAI-style "content_filter"
    blocked = ("PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "CONTENT_FILTER")
    if finish_reason.endswith("SAFETY") or finish_reason in blocked:
        raise SafetyBlockedError(f"output blocked: {finish_reason}")
    return message
