"""Household recipes («recetas de casa»): saved by chatting, shared by the couple, figures by code."""

import json
from datetime import UTC, datetime

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from tests.fakes import FakeProvider, tool_call

from mojo_picon.agents import AgentContext, build_graph
from mojo_picon.auth import UserContext
from mojo_picon.domain import Allergen, Profile, Sex
from mojo_picon.domain.household import HouseholdError, NotMemberError, code_hash, new_code
from mojo_picon.domain.household_recipe import MAX_HOUSEHOLD_RECIPES
from mojo_picon.guardrails.rules import GuardDecision
from mojo_picon.store import InMemoryStore
from mojo_picon.tools.energy import load_met_table
from mojo_picon.tools.food_search import FoodIndex
from mojo_picon.tools.foods import load_foods
from mojo_picon.tools.recipes import RecipeError, build_household_recipe, build_user_recipe, recipe_catalog

FOODS = load_foods()
NOW = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)
MIGUEL, NOELIA, INTRUDER = UserContext(uid="miguel"), UserContext(uid="noelia"), UserContext(uid="intrusa")
LENTEJAS = {"lentejas_cocidas": 600, "chorizo": 60}
OK = GuardDecision(level="ok", category="none")


async def couple(store):
    await store.setup_household(MIGUEL, "Casa", "Miguel", NOW)
    code = new_code()
    await store.create_invite(MIGUEL, code_hash(code), NOW)
    await store.join_household(NOELIA, code_hash(code), "Noelia", NOW)


def recipe(name="Lentejas de casa", ingredients=LENTEJAS, servings=3):
    return build_household_recipe(name, servings, ingredients, FOODS, NOW)


def test_a_household_recipe_keeps_ingredients_not_numbers_and_fits_the_table():
    saved = recipe()
    assert saved.id == "casa_lentejas_de_casa" and saved.ingredients == LENTEJAS
    assert not {"kcal", "per_100g", "nutrients"} & set(saved.model_dump())
    with pytest.raises(RecipeError, match="no están en la tabla"):
        recipe("Inventada", {"carne_de_unicornio": 200})


async def test_both_members_see_it_and_its_figures_come_from_the_table():
    store = InMemoryStore()
    await couple(store)
    await store.save_household_recipe(NOELIA, recipe(), NOW)

    [entry] = [e for e in await recipe_catalog(MIGUEL, store, FOODS) if e.kind == "casa"]
    assert entry.household.added_by == "noelia" and entry.servings == 3
    assert entry.food.serving_g == 220
    expected = sum(FOODS[f].nutrients_for(g).kcal for f, g in LENTEJAS.items())
    assert entry.food.nutrients_for(660).kcal == pytest.approx(expected)
    assert await recipe_catalog(INTRUDER, store, FOODS) == [
        e for e in await recipe_catalog(INTRUDER, store, FOODS) if e.kind == "biblioteca"
    ]


async def test_only_the_author_or_the_owner_deletes_or_replaces_it():
    store = InMemoryStore()
    await couple(store)
    await store.save_household_recipe(MIGUEL, recipe("De Miguel"), NOW)
    await store.save_household_recipe(NOELIA, recipe("De Noelia"), NOW)

    with pytest.raises(HouseholdError, match="solo quien"):
        await store.delete_household_recipe(NOELIA, "casa_de_miguel")
    with pytest.raises(HouseholdError, match="ese nombre"):
        await store.save_household_recipe(NOELIA, recipe("De Miguel"), NOW)
    await store.delete_household_recipe(MIGUEL, "casa_de_noelia")  # the owner can
    await store.delete_household_recipe(MIGUEL, "casa_de_miguel")
    assert await store.list_household_recipes(NOELIA) == []


async def test_an_intruder_cannot_delete_and_a_member_who_leaves_becomes_a_former_member():
    store = InMemoryStore()
    await couple(store)
    await store.save_household_recipe(NOELIA, recipe(), NOW)
    with pytest.raises(NotMemberError):
        await store.delete_household_recipe(INTRUDER, "casa_lentejas_de_casa")

    await store.leave_household(NOELIA)
    [kept] = await store.list_household_recipes(MIGUEL)
    assert kept.added_by is None  # «antiguo miembro»
    assert await store.list_household_recipes(NOELIA) == []


async def test_a_household_has_at_most_100_recipes():
    store = InMemoryStore()
    for i in range(MAX_HOUSEHOLD_RECIPES):
        await store.save_household_recipe(MIGUEL, recipe(f"Receta {i}"), NOW)
    with pytest.raises(HouseholdError, match="100 recetas"):
        await store.save_household_recipe(MIGUEL, recipe("Una más"), NOW)


# The agent's tools


@pytest.fixture
async def context():
    store = InMemoryStore()
    await couple(store)
    profile = Profile(age=30, sex=Sex.MALE, weight_kg=75, height_cm=178, allergens=frozenset({Allergen.GLUTEN}))
    await store.save_profile(MIGUEL, profile)
    return AgentContext(user=MIGUEL, store=store, foods=FOODS, food_index=FoodIndex(FOODS),
                        activities=load_met_table(), profile=profile)  # fmt: skip


def results(state) -> list[dict]:
    return [json.loads(m.text) for m in state["messages"] if isinstance(m, ToolMessage)]


def call(tool, **args):
    return AIMessage("", tool_calls=[{"name": tool, "id": f"call-{tool}", "type": "tool_call", "args": args}])


async def test_a_confirmed_recipe_is_saved_for_the_house_found_and_logged_by_serving(context):
    ingredients = [{"food_id": f, "grams": g} for f, g in LENTEJAS.items()]
    coach = [
        call("save_household_recipe", name="Lentejas de casa", servings=3, ingredients=ingredients),
        tool_call("search_recipes", query="de casa"),
        tool_call("log_meal", items=[{"food_id": "casa_lentejas_de_casa", "measure": "racion", "count": 1}]),
        AIMessage("Guardada para los dos y apuntada una ración."),
    ]
    state = await build_graph(FakeProvider(guardian=[OK], coach=coach), FOODS).ainvoke(
        {"messages": [HumanMessage("Guarda las lentejas para casa y apúntame una ración")]}, context=context
    )
    saved, found, logged = results(state)
    assert saved["guardada_en_casa"]["food_id"] == "casa_lentejas_de_casa"
    assert saved["guardada_en_casa"]["racion_g"] == 220
    [card] = found["recetas"]
    assert card["añadida_por"] == "Miguel" and card["raciones"] == 3
    assert logged["registrado"]["items"][0]["grams"] == 220
    [shared] = await context.store.list_household_recipes(NOELIA)
    assert shared.added_by == "miguel"


async def test_an_own_recipe_is_shared_as_a_copy_and_stays_private(context):
    await context.store.save_product(MIGUEL, build_user_recipe("Mis garbanzos", 2, {"garbanzos_cocidos": 400}, FOODS))
    coach = [call("share_recipe_with_household", food_id="mireceta_mis_garbanzos"), AIMessage("Compartida.")]
    state = await build_graph(FakeProvider(guardian=[OK], coach=coach), FOODS).ainvoke(
        {"messages": [HumanMessage("Comparte mis garbanzos con casa")]}, context=context
    )
    [shared] = results(state)
    assert shared["compartida_con_casa"]["food_id"] == "casa_mis_garbanzos"
    assert [p.id for p in await context.store.get_products(MIGUEL)] == ["mireceta_mis_garbanzos"]
    assert await context.store.get_products(NOELIA) == []  # her own products are untouched
    assert [r.id for r in await context.store.list_household_recipes(NOELIA)] == ["casa_mis_garbanzos"]


async def test_steps_and_link_go_with_a_household_recipe_and_with_a_shared_copy(context):
    link = "https://youtu.be/abcdefghijk"
    own = build_user_recipe("Mis garbanzos", 2, {"garbanzos_cocidos": 400}, FOODS, ["Calienta los garbanzos."], link)
    await context.store.save_product(MIGUEL, own)
    ingredients = [{"food_id": f, "grams": g} for f, g in LENTEJAS.items()]
    steps = ["Sofríe el chorizo.", "Añade las lentejas."]
    coach = [
        call("save_household_recipe", name="Lentejas de casa", servings=3, ingredients=ingredients, steps=steps),
        tool_call("share_recipe_with_household", "c2", food_id="mireceta_mis_garbanzos"),
        AIMessage("Hecho."),
    ]
    state = await build_graph(FakeProvider(guardian=[OK], coach=coach), FOODS).ainvoke(
        {"messages": [HumanMessage("Guárdalas para casa")]}, context=context
    )
    saved, shared = results(state)
    assert saved["guardada_en_casa"]["pasos"] == ["Sofríe el chorizo.", "Añade las lentejas."]
    assert shared["compartida_con_casa"]["pasos"] == ["Calienta los garbanzos."]
    assert shared["compartida_con_casa"]["enlace"] == link
    seen_by_noelia = {r.id: r for r in await context.store.list_household_recipes(NOELIA)}
    assert seen_by_noelia["casa_mis_garbanzos"].source_url == link
    catalog = {e.food.id: e for e in await recipe_catalog(NOELIA, context.store, FOODS)}
    assert catalog["casa_lentejas_de_casa"].steps == ("Sofríe el chorizo.", "Añade las lentejas.")
