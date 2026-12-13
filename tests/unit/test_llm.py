from dataclasses import replace

import pytest
from langchain_core.messages import AIMessage

from mojo_picon.config import Settings
from mojo_picon.llm import (
    MAX_OUTPUT_TOKENS,
    TEMPERATURES,
    GeminiProvider,
    LiteLLMProvider,
    Role,
    SafetyBlockedError,
    accepts_temperature,
    ensure_not_blocked,
    model_provider,
)


def _deployments(provider: LiteLLMProvider, role: Role) -> dict[str, dict]:
    router = provider.get(role).router
    return {d["model_name"]: d["litellm_params"] for d in router.model_list}


def test_the_gateway_tries_gemini_then_the_fallbacks_in_order_on_the_eu_endpoint():
    provider = LiteLLMProvider.from_settings(Settings())
    deployments = _deployments(provider, Role.COACH)
    assert deployments["coach"]["model"] == "vertex_ai/gemini-3.8-flash"
    assert deployments["coach-fallback-1"]["model"] == "vertex_ai/gemini-3.5-flash"
    assert deployments["coach-fallback-2"]["model"] == "vertex_ai/claude-haiku-4-5@20251001"
    assert all(d["vertex_location"] == "eu" for d in deployments.values())
    assert deployments["coach-fallback-1"]["api_base"] == "https://aiplatform.eu.rep.googleapis.com"
    assert provider.get(Role.COACH).router.fallbacks == [{"coach": ["coach-fallback-1", "coach-fallback-2"]}]


def test_limits_apply_to_every_model_and_only_gemini_gets_the_thinking_level():
    deployments = _deployments(LiteLLMProvider.from_settings(Settings()), Role.GUARDIAN)
    for params in deployments.values():
        assert params["timeout"] == 20 and params["max_tokens"] == 1024
    # Gemini 3.5 Flash-Lite takes no temperature; the fallbacks (3.5 Flash, Claude) get 0
    assert "temperature" not in deployments["guardian"]
    assert deployments["guardian-fallback-1"]["temperature"] == deployments["guardian-fallback-2"]["temperature"] == 0
    assert deployments["guardian"]["reasoning_effort"] == "low"
    assert deployments["guardian-fallback-1"]["reasoning_effort"] == "low"  # another Gemini
    assert "reasoning_effort" not in deployments["guardian-fallback-2"]  # Claude would think and bill for it


def test_without_a_fallback_model_gemini_answers_alone():
    provider = LiteLLMProvider.from_settings(replace(Settings(), fallback_models=[]))
    assert list(_deployments(provider, Role.PLANNER)) == ["planner"]


def test_direct_mode_skips_the_gateway():
    assert isinstance(model_provider(replace(Settings(), llm_gateway="direct")), GeminiProvider)
    assert isinstance(model_provider(Settings()), LiteLLMProvider)


def test_a_safety_block_reported_by_litellm_is_still_a_block():
    blocked = AIMessage(content="", response_metadata={"finish_reason": "content_filter"})
    with pytest.raises(SafetyBlockedError):
        ensure_not_blocked(blocked)


def test_fallback_models_come_from_a_comma_separated_variable(monkeypatch):
    monkeypatch.setenv("FALLBACK_MODELS", "gemini-3.5-flash-lite, claude-haiku-4-5@20251001")
    assert Settings.from_env().fallback_models == ["gemini-3.5-flash-lite", "claude-haiku-4-5@20251001"]
    monkeypatch.setenv("FALLBACK_MODELS", "")
    assert Settings.from_env().fallback_models == []


def test_a_role_can_use_its_own_model_and_the_others_keep_gemini():
    settings = replace(Settings(), role_models={"guardian": "gemini-3.5-flash-lite"})
    provider = LiteLLMProvider.from_settings(settings)
    guardian = _deployments(provider, Role.GUARDIAN)
    assert guardian["guardian"]["model"] == "vertex_ai/gemini-3.5-flash-lite"
    assert guardian["guardian"]["api_base"] == "https://aiplatform.eu.rep.googleapis.com"
    assert guardian["guardian"]["reasoning_effort"] == "low"
    assert _deployments(provider, Role.COACH)["coach"]["model"] == "vertex_ai/gemini-3.8-flash"


def test_a_role_on_a_fallback_model_does_not_fall_back_to_itself():
    provider = LiteLLMProvider.from_settings(replace(Settings(), role_models={"planner": "gemini-3.5-flash"}))
    deployments = _deployments(provider, Role.PLANNER)
    assert [d["model"] for d in deployments.values()] == [
        "vertex_ai/gemini-3.5-flash",
        "vertex_ai/claude-haiku-4-5@20251001",
    ]


def test_direct_mode_also_takes_the_model_of_the_role():
    provider = GeminiProvider.from_settings(replace(Settings(), role_models={"guardian": "gemini-3.1-flash-lite"}))
    assert provider.get(Role.GUARDIAN).model.endswith("gemini-3.1-flash-lite")
    assert provider.get(Role.COACH).model.endswith("gemini-3.8-flash")


def test_temperature_is_only_sent_to_models_that_take_it():
    # LiteLLM 1.112 rejects a temperature for Gemini 3.5 Flash-Lite and 3.8 Flash (develop, 2026-12-11)
    provider = LiteLLMProvider.from_settings(Settings())  # 3.8 Flash for every role, Flash-Lite for the guardian
    for role in Role:
        params = _deployments(provider, role)[role.value]
        assert "temperature" not in params and params["max_tokens"] == MAX_OUTPUT_TOKENS[role]
    fallback = _deployments(provider, Role.PLANNER)["planner-fallback-1"]  # gemini-3.5-flash takes it
    assert fallback["temperature"] == TEMPERATURES[Role.PLANNER]
    assert accepts_temperature("vertex_ai/claude-haiku-4-5")
    assert not accepts_temperature("vertex_ai/gemini-3.8-flash")


def test_the_guardian_call_is_accepted_by_litellm():
    """The parameters the router would send pass LiteLLM's own check, without calling Vertex."""
    from litellm.utils import get_optional_params

    provider = LiteLLMProvider.from_settings(replace(Settings(), role_models={"guardian": "gemini-3.5-flash-lite"}))
    params = _deployments(provider, Role.GUARDIAN)["guardian"]
    get_optional_params(
        model=params["model"].split("/", 1)[1],
        custom_llm_provider="vertex_ai",
        temperature=params.get("temperature"),
        max_tokens=params["max_tokens"],
    )
