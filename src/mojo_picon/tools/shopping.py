"""The household's shopping list: add, view, tick off and remove (UC-08 amended, specs/shared-household.md).

Used by the Coach's tools, the MCP server and the REST API alike (ADR-17). Which household is never a
parameter: the store resolves it from the user's uid. Quantities are converted and added up here, by
code; the model only passes what the user said (food, quantity, unit).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from pydantic import BaseModel, Field

from mojo_picon.auth.context import UserContext
from mojo_picon.domain.food import Food
from mojo_picon.domain.household import FORMER_MEMBER, Household, clean_name
from mojo_picon.domain.shopping import (
    OTHER_SECTION,
    ItemSource,
    ShoppingError,
    ShoppingItem,
    format_amounts,
    item_id,
    merge,
    to_amount,
)
from mojo_picon.store.base import Store
from mojo_picon.tools.food_search import STOPWORDS, FoodIndex
from mojo_picon.tools.foods import normalize

MAX_PER_CALL = 30


class ShoppingRequest(BaseModel):
    """One thing to add: a food of the table (food_id from search_food) or free text (papel de cocina)."""

    food_id: str | None = None
    text: str | None = Field(default=None, max_length=80)
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = None  # g, kg, ml, l, unidad, docena, paquete, bote, lata, botella…


class ShoppingLine(BaseModel):
    id: str
    name: str
    amount: str  # «2 l + 1 paquete», computed by format_amounts
    checked: bool
    added_by: str
    checked_by: str | None = None


class ShoppingListView(BaseModel):
    household: str | None
    members: list[str]
    pending: int
    sections: dict[str, list[ShoppingLine]]
    updated_at: datetime | None = None


def section_of(text: str, index: FoodIndex | None) -> str:
    """The supermarket section of free text («leche» -> lacteos), only when it is clear: every
    candidate in the same section and no typo correction («jabón» must not become «jamón»).
    The text stays as typed; nothing is assumed about which food it is."""
    if index is None:
        return OTHER_SECTION
    words = set(normalize(text).split()) - STOPWORDS
    # Only candidates whose matched name or synonym holds every word typed: this drops typo fixes
    candidates = [c for c in index.search(text).candidates if words and words <= set(normalize(c.matched).split())]
    sections = {index.foods[c.food_id].section or OTHER_SECTION for c in candidates}
    return sections.pop() if len(sections) == 1 else OTHER_SECTION


def build_items(
    requests: list[ShoppingRequest],
    foods: Mapping[str, Food],
    now: datetime,
    source: ItemSource,
    index: FoodIndex | None = None,
) -> list[ShoppingItem]:
    if not requests:
        raise ShoppingError("no hay nada que añadir")
    if len(requests) > MAX_PER_CALL:
        raise ShoppingError(f"como mucho {MAX_PER_CALL} artículos de una vez")
    items: dict[str, ShoppingItem] = {}
    for request in requests:
        if request.food_id:
            food = foods.get(request.food_id)
            if food is None:
                raise ShoppingError(f"alimento desconocido «{request.food_id}»: búscalo antes con search_food")
            text, section = food.name, food.section or OTHER_SECTION
        else:
            text = clean_name(request.text or "", 80)
            if not text:
                raise ShoppingError("cada artículo necesita un alimento o un texto")
            section = section_of(text, index)
        amounts = {}
        if request.quantity is not None:
            if not request.unit:
                raise ShoppingError(f"falta la unidad de «{text}» (g, kg, l, unidad, paquete…)")
            unit, value = to_amount(request.quantity, request.unit)
            amounts[unit] = value
        new = ShoppingItem(
            id=item_id(request.food_id, text),
            food_id=request.food_id,
            text=text,
            section=section,
            amounts=amounts,
            added_at=now,
            updated_at=now,
            source=source,
        )
        previous = items.get(new.id)
        if previous:  # the same thing twice in one request: add up here too
            new = merge(previous, new)
        items[new.id] = new
    return list(items.values())


async def add_to_list(
    ctx: UserContext,
    store: Store,
    foods: Mapping[str, Food],
    requests: list[ShoppingRequest],
    now: datetime,
    source: ItemSource = ItemSource.CHAT,
    index: FoodIndex | None = None,
) -> list[ShoppingLine]:
    items = await store.add_shopping_items(ctx, build_items(requests, foods, now, source, index), now)
    household = await store.get_household(ctx)
    return [_line(item, household) for item in items]


async def view(ctx: UserContext, store: Store) -> ShoppingListView:
    household = await store.get_household(ctx)
    items = await store.list_shopping(ctx)
    sections: dict[str, list[ShoppingLine]] = {}
    for item in sorted(items, key=lambda i: (i.checked, i.section, i.text.lower())):
        sections.setdefault(item.section, []).append(_line(item, household))
    return ShoppingListView(
        household=household.name if household else None,
        members=[m.display_name or FORMER_MEMBER for m in household.ordered_members()] if household else [],
        pending=sum(not i.checked for i in items),
        sections=sections,
        updated_at=max((i.updated_at for i in items), default=None),
    )


async def check(ctx: UserContext, store: Store, item_id: str, now: datetime, checked: bool = True) -> ShoppingLine:
    item = await store.check_shopping_item(ctx, item_id, checked, now)
    return _line(item, await store.get_household(ctx))


async def remove(ctx: UserContext, store: Store, item_id: str) -> None:
    await store.remove_shopping_item(ctx, item_id)


def _line(item: ShoppingItem, household: Household | None) -> ShoppingLine:
    def name(uid: str | None) -> str:
        return household.display_name(uid) if household else FORMER_MEMBER

    return ShoppingLine(
        id=item.id,
        name=item.text,
        amount=format_amounts(item.amounts),
        checked=item.checked,
        added_by=name(item.added_by),
        checked_by=name(item.checked_by) if item.checked else None,
    )
