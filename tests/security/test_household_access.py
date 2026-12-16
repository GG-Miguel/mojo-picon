"""Attack: reading or changing another household's list, or acting after being removed (ADR-14, ADR-27).

The defence is structural, as for the diary: no tool or store method takes a uid or a household id
from outside. The store resolves the household from the caller's uid and checks membership inside the
same transaction, so a context created before a member was removed cannot keep writing. Joining or
leaving is not a tool at all: only the web app can do it.
"""

import inspect
from datetime import UTC, datetime

import pytest

from mojo_picon.agents.tools import COACH_TOOLS
from mojo_picon.auth import UserContext
from mojo_picon.domain.household import HouseholdError, NotMemberError, code_hash, new_code
from mojo_picon.store import InMemoryStore
from mojo_picon.store.base import Store
from mojo_picon.tools import shopping
from mojo_picon.tools.foods import load_foods
from mojo_picon.tools.shopping import ShoppingRequest

FOODS = load_foods()
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
MIGUEL, NOELIA, INTRUDER = UserContext(uid="miguel"), UserContext(uid="noelia"), UserContext(uid="intrusa")
FORBIDDEN = {"uid", "user_id", "user", "owner", "owner_id", "path", "household", "household_id"}


@pytest.mark.parametrize("function", [shopping.add_to_list, shopping.view, shopping.check, shopping.remove])
def test_shopping_functions_take_no_identity(function):
    assert not FORBIDDEN & set(inspect.signature(function).parameters)


@pytest.mark.parametrize(
    "method",
    [name for name in dir(Store) if "shopping" in name or "household" in name or name == "clear_checked"],
)
def test_store_household_methods_take_no_household_id(method):
    assert not {"household", "household_id"} & set(inspect.signature(getattr(Store, method)).parameters)


# Household tools the spec allows (shared-household.md, Authorization): they only add content to the
# caller's own household; none of them changes who belongs to it.
CONTENT_TOOLS = {"save_household_recipe", "share_recipe_with_household"}


def test_the_agent_cannot_join_leave_or_invite():
    names = {t.name for t in COACH_TOOLS} - CONTENT_TOOLS
    assert not {n for n in names if any(w in n for w in ("join", "leave", "invite", "household", "member"))}
    assert {t.name for t in COACH_TOOLS} >= CONTENT_TOOLS


async def couple(store):
    await store.setup_household(MIGUEL, "Casa", "Miguel", NOW)
    code = new_code()
    await store.create_invite(MIGUEL, code_hash(code), NOW)
    await store.join_household(NOELIA, code_hash(code), "Noelia", NOW)


async def test_another_user_sees_and_changes_nothing_of_the_household():
    store = InMemoryStore()
    await couple(store)
    await shopping.add_to_list(MIGUEL, store, FOODS, [ShoppingRequest(text="pan")], NOW)

    assert (await shopping.view(INTRUDER, store)).sections == {}
    for attempt in (
        shopping.check(INTRUDER, store, "txt_pan", NOW),
        shopping.remove(INTRUDER, store, "txt_pan"),
    ):
        with pytest.raises(NotMemberError):
            await attempt
    # Adding creates the intruder's own household of one: the couple's list is untouched
    await shopping.add_to_list(INTRUDER, store, FOODS, [ShoppingRequest(text="pan")], NOW)
    [pan] = (await shopping.view(MIGUEL, store)).sections["otros"]
    assert pan.added_by == "Miguel"


async def test_a_removed_member_loses_access_at_once():
    store = InMemoryStore()
    await couple(store)
    noelia_before = UserContext(uid="noelia")  # a context created before the removal, as in a running turn
    await store.remove_member(MIGUEL, "noelia")

    with pytest.raises(NotMemberError):
        await store.clear_checked(noelia_before)
    await shopping.add_to_list(noelia_before, store, FOODS, [ShoppingRequest(text="pan")], NOW)
    assert (await shopping.view(MIGUEL, store)).sections == {}  # it went to her own new list


async def test_a_member_cannot_remove_the_owner_or_a_stranger():
    store = InMemoryStore()
    await couple(store)
    with pytest.raises(HouseholdError, match="solo quien creó"):
        await store.remove_member(NOELIA, "miguel")
    with pytest.raises(HouseholdError, match="no es otro miembro"):
        await store.remove_member(MIGUEL, "intrusa")
