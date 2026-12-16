"""FirestoreStore's household and shopping list against the Firestore emulator (specs/shared-household.md).

The unit tests run the same scenarios on InMemoryStore; these check the Firestore transactions, the
documents and the paths. Skipped unless FIRESTORE_EMULATOR_HOST is set:

docker compose up -d firestore   # or: gcloud emulators firestore start --host-port=localhost:8080
FIRESTORE_EMULATOR_HOST=localhost:8080 uv run pytest -m integration
"""

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from mojo_picon.auth import UserContext
from mojo_picon.domain.household import HouseholdError, NotMemberError, code_hash, new_code
from mojo_picon.domain.shopping import ShoppingError
from mojo_picon.store.firestore import FirestoreStore
from mojo_picon.tools import shopping
from mojo_picon.tools.foods import load_foods
from mojo_picon.tools.recipes import build_household_recipe
from mojo_picon.tools.shopping import ShoppingRequest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="Firestore emulator not running"),
]

FOODS = load_foods()
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
MILK = "leche_semidesnatada"


@pytest.fixture
def store():
    return FirestoreStore.connect(project_id="demo-mojo-picon")


@pytest.fixture
def people():
    run = uuid.uuid4().hex[:8]  # fresh users on every run; the emulator keeps data between runs
    return tuple(UserContext(uid=f"{name}-{run}") for name in ("miguel", "noelia", "otra"))


async def couple(store, miguel, noelia) -> str:
    await store.setup_household(miguel, "Casa", "Miguel", NOW)
    code = new_code()
    await store.create_invite(miguel, code_hash(code), NOW)
    await store.join_household(noelia, code_hash(code), "Noelia", NOW)
    return code


def milk(liters: float) -> ShoppingRequest:
    return ShoppingRequest(food_id=MILK, quantity=liters, unit="l")


async def test_a_couple_shares_one_list(store, people):
    miguel, noelia, _ = people
    await couple(store, miguel, noelia)
    await shopping.add_to_list(miguel, store, FOODS, [milk(1)], NOW)
    await shopping.add_to_list(noelia, store, FOODS, [milk(2), ShoppingRequest(text="jabón")], NOW)

    view = await shopping.view(miguel, store)
    assert view == await shopping.view(noelia, store)
    assert view.members == ["Miguel", "Noelia"]
    assert view.sections["lacteos"][0].amount == "3 l"

    ticked = await shopping.check(noelia, store, "txt_jabon", NOW)
    assert ticked.checked_by == "Noelia"
    assert await store.clear_checked(miguel) == 1


async def test_concurrent_adds_are_merged_by_the_transaction(store, people):
    miguel, noelia, _ = people
    await couple(store, miguel, noelia)
    await asyncio.gather(*(shopping.add_to_list(u, store, FOODS, [milk(1)], NOW) for u in [miguel, noelia] * 3))
    [line] = (await shopping.view(miguel, store)).sections["lacteos"]
    assert line.amount == "6 l"


async def test_joining_carries_the_pending_items_and_ends_the_old_household(store, people):
    miguel, noelia, _ = people
    await store.setup_household(miguel, "Casa", "Miguel", NOW)
    await shopping.add_to_list(noelia, store, FOODS, [milk(1), ShoppingRequest(text="pilas")], NOW)
    await shopping.check(noelia, store, "txt_pilas", NOW)
    old_id = (await store.get_household(noelia)).id

    code = new_code()
    await store.create_invite(miguel, code_hash(code), NOW)
    await store.join_household(noelia, code_hash(code), "Noelia", NOW)

    view = await shopping.view(miguel, store)
    assert view.sections["lacteos"][0].amount == "1 l" and "otros" not in view.sections
    assert not (await store._household(old_id).get()).exists


async def test_codes_are_single_use_and_expire(store, people):
    miguel, noelia, otra = people
    code = await couple(store, miguel, noelia)
    with pytest.raises(HouseholdError, match="no es válido"):
        await store.preview_invite(otra, code_hash(code), NOW)
    await store.leave_household(noelia)

    fresh = new_code()
    await store.create_invite(miguel, code_hash(fresh), NOW)
    with pytest.raises(HouseholdError, match="no es válido"):
        await store.join_household(otra, code_hash(fresh), "Otra", NOW + timedelta(hours=49))
    assert (await store.preview_invite(otra, code_hash(fresh), NOW)).name == "Casa"


async def test_a_removed_member_loses_access_and_is_not_named(store, people):
    miguel, noelia, _ = people
    await couple(store, miguel, noelia)
    await shopping.add_to_list(noelia, store, FOODS, [milk(1)], NOW)
    await store.remove_member(miguel, noelia.uid)

    with pytest.raises(NotMemberError):
        await store.clear_checked(noelia)
    assert not (await store._pointer(noelia.uid).get()).exists
    [line] = (await shopping.view(miguel, store)).sections["lacteos"]
    assert line.added_by == "antiguo miembro"


async def test_strangers_cannot_touch_the_list(store, people):
    miguel, noelia, otra = people
    await couple(store, miguel, noelia)
    await shopping.add_to_list(miguel, store, FOODS, [ShoppingRequest(text="pan")], NOW)
    assert (await shopping.view(otra, store)).sections == {}
    with pytest.raises(NotMemberError):
        await shopping.remove(otra, store, "txt_pan")


async def test_the_last_member_leaving_deletes_the_household(store, people):
    miguel, noelia, _ = people
    await couple(store, miguel, noelia)
    await shopping.add_to_list(noelia, store, FOODS, [milk(1)], NOW)
    household_id = (await store.get_household(miguel)).id
    await store.delete_user(noelia)  # leaves first
    await store.leave_household(miguel)  # the owner, now alone

    assert not (await store._household(household_id).get()).exists
    assert [s async for s in store._household(household_id).collection("items").stream()] == []


async def test_errors_from_the_list(store, people):
    miguel, _, _ = people
    await store.setup_household(miguel, "Casa", "Miguel", NOW)
    with pytest.raises(ShoppingError):
        await shopping.check(miguel, store, "no_existe", NOW)


async def test_household_recipes_are_shared_guarded_and_kept_as_former_member(store, people):
    miguel, noelia, other = people
    await couple(store, miguel, noelia)
    recipe = build_household_recipe("Lentejas de casa", 3, {"lentejas_cocidas": 600, "chorizo": 60}, FOODS, NOW)
    await store.save_household_recipe(noelia, recipe, NOW)

    [seen] = await store.list_household_recipes(miguel)
    assert seen.added_by == noelia.uid and seen.ingredients == {"lentejas_cocidas": 600, "chorizo": 60}
    assert await store.list_household_recipes(other) == []
    with pytest.raises(NotMemberError):
        await store.delete_household_recipe(other, recipe.id)

    await store.save_household_recipe(miguel, build_household_recipe("De Miguel", 2, {MILK: 500}, FOODS, NOW), NOW)
    with pytest.raises(HouseholdError, match="solo quien"):
        await store.delete_household_recipe(noelia, "casa_de_miguel")

    await store.leave_household(noelia)
    kept = {r.id: r for r in await store.list_household_recipes(miguel)}
    assert kept[recipe.id].added_by is None and kept["casa_de_miguel"].added_by == miguel.uid
    await store.delete_household_recipe(miguel, recipe.id)  # the owner deletes a former member's recipe
    assert [r.id for r in await store.list_household_recipes(miguel)] == ["casa_de_miguel"]
