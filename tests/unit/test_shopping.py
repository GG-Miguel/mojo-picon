import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from mojo_picon.auth import UserContext
from mojo_picon.domain.household import (
    CODE_ALPHABET,
    CODE_LENGTH,
    FORMER_MEMBER,
    MAX_MEMBERS,
    HouseholdError,
    NotMemberError,
    code_hash,
    new_code,
    normalize_code,
)
from mojo_picon.domain.shopping import MAX_ITEMS, ShoppingError, Unit, format_amounts, item_id, to_amount
from mojo_picon.store import InMemoryStore
from mojo_picon.tools import shopping
from mojo_picon.tools.food_search import FoodIndex
from mojo_picon.tools.foods import load_foods
from mojo_picon.tools.shopping import ShoppingRequest, section_of

FOODS = load_foods()
MIGUEL = UserContext(uid="miguel")
NOELIA = UserContext(uid="noelia")
OTHER = UserContext(uid="otra")
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


async def couple(store: InMemoryStore) -> str:
    """Miguel creates «Casa» and Noelia joins with his code. Returns the code used."""
    await store.setup_household(MIGUEL, "Casa", "Miguel", NOW)
    code = new_code()
    await store.create_invite(MIGUEL, code_hash(code), NOW)
    await store.join_household(NOELIA, code_hash(code), "Noelia", NOW)
    return code


def milk(quantity=None, unit=None) -> ShoppingRequest:
    return ShoppingRequest(food_id="leche_semidesnatada", quantity=quantity, unit=unit)


# Domain


def test_units_are_converted_by_code_and_unknown_ones_rejected():
    assert to_amount(2, "litros") == (Unit.ML, 2000)
    assert to_amount(1.5, "Kg") == (Unit.G, 1500)
    assert to_amount(1, "docena") == (Unit.UNIT, 12)
    with pytest.raises(ShoppingError):
        to_amount(2, "puñado")
    with pytest.raises(ShoppingError):
        to_amount(0, "g")


def test_amounts_are_shown_without_converting_between_kinds():
    assert format_amounts({Unit.ML: 2000, Unit.PACK: 1}) == "2 l + 1 paquete"
    assert format_amounts({Unit.G: 500}) == "500 g"
    assert format_amounts({Unit.UNIT: 6}) == "6 unidades"
    assert format_amounts({}) == ""


def test_the_same_free_text_is_one_line():
    assert item_id(None, "Papel de cocina") == item_id(None, "papel  de COCINA") == "txt_papel_de_cocina"
    assert item_id("arroz_blanco", "Arroz") == "arroz_blanco"


def test_codes_are_typeable_and_only_their_hash_is_kept():
    code = new_code()
    assert len(code) == CODE_LENGTH and set(code) <= set(CODE_ALPHABET)
    assert normalize_code(f" {code[:4].lower()}-{code[4:]} ") == code
    assert code_hash(code) == code_hash(code.lower()) and code not in code_hash(code)


# Household


async def test_a_couple_shares_one_list_and_sees_who_did_what():
    store = InMemoryStore()
    await couple(store)
    await shopping.add_to_list(MIGUEL, store, FOODS, [milk(1, "l")], NOW)
    await shopping.add_to_list(NOELIA, store, FOODS, [milk(2, "litros")], NOW)
    [line] = await shopping.add_to_list(NOELIA, store, FOODS, [ShoppingRequest(text="papel de cocina")], NOW)
    assert line.added_by == "Noelia"

    seen_by_miguel = await shopping.view(MIGUEL, store)
    assert seen_by_miguel == await shopping.view(NOELIA, store)
    assert seen_by_miguel.members == ["Miguel", "Noelia"]
    [leche] = seen_by_miguel.sections["lacteos"]
    assert leche.amount == "3 l"  # one line, added up by code

    ticked = await shopping.check(NOELIA, store, "leche_semidesnatada", NOW)
    assert ticked.checked and ticked.checked_by == "Noelia"
    assert (await shopping.view(MIGUEL, store)).pending == 1


async def test_a_ticked_item_added_again_starts_over():
    store = InMemoryStore()
    await shopping.add_to_list(MIGUEL, store, FOODS, [milk(1, "l")], NOW)
    await shopping.check(MIGUEL, store, "leche_semidesnatada", NOW)
    [line] = await shopping.add_to_list(MIGUEL, store, FOODS, [milk(2, "l")], NOW)
    assert (line.checked, line.amount) == (False, "2 l")


async def test_concurrent_adds_of_the_same_food_lose_nothing():
    store = InMemoryStore()
    await couple(store)
    await asyncio.gather(*(shopping.add_to_list(u, store, FOODS, [milk(1, "l")], NOW) for u in [MIGUEL, NOELIA] * 5))
    [leche] = (await shopping.view(MIGUEL, store)).sections["lacteos"]
    assert leche.amount == "10 l"


async def test_a_user_without_household_gets_a_household_of_one():
    store = InMemoryStore()
    await shopping.add_to_list(OTHER, store, FOODS, [milk()], NOW)
    household = await store.get_household(OTHER)
    assert household is not None and list(household.members) == ["otra"]


async def test_the_joiners_pending_items_are_carried_and_merged():
    store = InMemoryStore()
    await store.setup_household(MIGUEL, "Casa", "Miguel", NOW)
    await shopping.add_to_list(MIGUEL, store, FOODS, [milk(1, "l")], NOW)
    await shopping.add_to_list(NOELIA, store, FOODS, [milk(1, "l"), ShoppingRequest(text="jabón")], NOW)
    await shopping.add_to_list(NOELIA, store, FOODS, [ShoppingRequest(text="pilas")], NOW)
    await shopping.check(NOELIA, store, "txt_pilas", NOW)  # already bought: not carried
    old = (await store.get_household(NOELIA)).id

    code = new_code()
    await store.create_invite(MIGUEL, code_hash(code), NOW)
    await store.join_household(NOELIA, code_hash(code), "Noelia", NOW)

    view = await shopping.view(MIGUEL, store)
    assert view.sections["lacteos"][0].amount == "2 l"
    assert [line.name for line in view.sections["otros"]] == ["jabón"]
    assert old not in store._households  # her household of one is gone


async def test_codes_are_single_use_expire_and_fail_alike():
    store = InMemoryStore()
    code = await couple(store)
    await store.leave_household(NOELIA)
    for wrong in [code, "AAAAAAAA"]:
        with pytest.raises(HouseholdError, match="no es válido o ha caducado"):
            await store.preview_invite(OTHER, code_hash(wrong), NOW)

    fresh = new_code()
    await store.create_invite(MIGUEL, code_hash(fresh), NOW)
    with pytest.raises(HouseholdError, match="no es válido o ha caducado"):
        await store.join_household(OTHER, code_hash(fresh), "Otra", NOW + timedelta(hours=49))


async def test_a_household_holds_a_couple():
    assert MAX_MEMBERS == 2
    store = InMemoryStore()
    await couple(store)
    with pytest.raises(HouseholdError, match="completo"):
        await store.create_invite(MIGUEL, code_hash(new_code()), NOW)


async def test_only_the_owner_invites_and_after_choosing_a_name():
    store = InMemoryStore()
    await store.setup_household(MIGUEL, "Casa", "", NOW)
    with pytest.raises(HouseholdError, match="nombre"):
        await store.create_invite(MIGUEL, code_hash(new_code()), NOW)


async def test_a_member_cannot_join_a_second_shared_household():
    store = InMemoryStore()
    await couple(store)
    await store.setup_household(OTHER, "Piso", "Otra", NOW)
    code = new_code()
    await store.create_invite(OTHER, code_hash(code), NOW)
    with pytest.raises(HouseholdError, match="ya compartes"):
        await store.join_household(NOELIA, code_hash(code), "Noelia", NOW)


async def test_leaving_unnames_the_member_and_the_last_one_deletes_the_household():
    store = InMemoryStore()
    await couple(store)
    await shopping.add_to_list(NOELIA, store, FOODS, [milk()], NOW)
    await store.leave_household(MIGUEL)  # the owner leaves: Noelia takes over
    household = await store.get_household(NOELIA)
    assert household.owner() == "noelia"

    await store.leave_household(NOELIA)
    assert store._households == {} and store._items == {}


async def test_former_members_are_not_named():
    store = InMemoryStore()
    await couple(store)
    await shopping.add_to_list(NOELIA, store, FOODS, [milk()], NOW)
    await store.remove_member(MIGUEL, "noelia")
    [line] = (await shopping.view(MIGUEL, store)).sections["lacteos"]
    assert line.added_by == FORMER_MEMBER


async def test_deleting_the_account_leaves_the_household():
    store = InMemoryStore()
    await couple(store)
    await shopping.add_to_list(NOELIA, store, FOODS, [milk()], NOW)
    await store.delete_user(NOELIA)
    household = await store.get_household(MIGUEL)
    assert list(household.members) == ["miguel"]
    assert all(i.added_by is None for i in await store.list_shopping(MIGUEL))


async def test_the_list_has_a_limit():
    store = InMemoryStore()
    for start in range(0, MAX_ITEMS, 30):
        batch = [ShoppingRequest(text=f"cosa {n}") for n in range(start, min(start + 30, MAX_ITEMS))]
        await shopping.add_to_list(MIGUEL, store, FOODS, batch, NOW)
    with pytest.raises(ShoppingError, match=str(MAX_ITEMS)):
        await shopping.add_to_list(MIGUEL, store, FOODS, [ShoppingRequest(text="una más")], NOW)


async def test_unknown_foods_and_missing_units_are_reported():
    store = InMemoryStore()
    with pytest.raises(ShoppingError, match="search_food"):
        await shopping.add_to_list(MIGUEL, store, FOODS, [ShoppingRequest(food_id="unicornio")], NOW)
    with pytest.raises(ShoppingError, match="unidad"):
        await shopping.add_to_list(MIGUEL, store, FOODS, [milk(quantity=2)], NOW)


async def test_a_non_member_has_no_list():
    store = InMemoryStore()
    await couple(store)
    assert (await shopping.view(OTHER, store)).sections == {}
    with pytest.raises(NotMemberError):
        await store.clear_checked(OTHER)


def test_free_text_gets_a_section_only_when_it_is_clear():
    index = FoodIndex(FOODS)
    assert section_of("leche", index) == "lacteos"  # three milks, all in lácteos
    assert section_of("Huevos", index) == "huevos"
    assert section_of("tomates", index) == "fruteria"
    assert section_of("jabón", index) == "otros"  # a typo of «jamón» for the search: not used
    assert section_of("papel de cocina", index) == "otros"
    assert section_of("leche", None) == "otros"
