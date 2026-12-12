"""The household's shopping list (UC-08 amended, specs/shared-household.md).

Quantities are added up by code (Principle 1). An item keeps one amount per unit kind: «500 g de arroz»
plus «1 paquete de arroz» is shown as both, never converted with a guessed weight. Adding the same food
twice updates one line, so two members adding «leche» at once do not create two lines: the item id is
the food id (or a slug of the free text), and the store merges inside a transaction.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

MAX_ITEMS = 200
OTHER_SECTION = "otros"


class ShoppingError(ValueError):
    """The item cannot be added or changed; the message is for the user (Spanish)."""


class Unit(StrEnum):
    G = "g"
    ML = "ml"
    UNIT = "unidad"
    PACK = "paquete"


# What users and the model write -> (unit, factor). Only exact conversions: kg -> g, l -> ml, docena -> 12.
UNIT_ALIASES: dict[str, tuple[Unit, float]] = {
    "g": (Unit.G, 1),
    "gr": (Unit.G, 1),
    "gramo": (Unit.G, 1),
    "gramos": (Unit.G, 1),
    "kg": (Unit.G, 1000),
    "kilo": (Unit.G, 1000),
    "kilos": (Unit.G, 1000),
    "ml": (Unit.ML, 1),
    "mililitro": (Unit.ML, 1),
    "mililitros": (Unit.ML, 1),
    "l": (Unit.ML, 1000),
    "litro": (Unit.ML, 1000),
    "litros": (Unit.ML, 1000),
    "unidad": (Unit.UNIT, 1),
    "unidades": (Unit.UNIT, 1),
    "ud": (Unit.UNIT, 1),
    "uds": (Unit.UNIT, 1),
    "pieza": (Unit.UNIT, 1),
    "piezas": (Unit.UNIT, 1),
    "docena": (Unit.UNIT, 12),
    "docenas": (Unit.UNIT, 12),
    "paquete": (Unit.PACK, 1),
    "paquetes": (Unit.PACK, 1),
    "bote": (Unit.PACK, 1),
    "botes": (Unit.PACK, 1),
    "lata": (Unit.PACK, 1),
    "latas": (Unit.PACK, 1),
    "bolsa": (Unit.PACK, 1),
    "bolsas": (Unit.PACK, 1),
    "botella": (Unit.PACK, 1),
    "botellas": (Unit.PACK, 1),
    "brick": (Unit.PACK, 1),
    "bricks": (Unit.PACK, 1),
}
# Above these, an amount is a typo or a misunderstanding, not a household's shopping
MAX_AMOUNT = {Unit.G: 50_000, Unit.ML: 50_000, Unit.UNIT: 200, Unit.PACK: 100}


class ItemSource(StrEnum):
    CHAT = "chat"
    APP = "app"
    MCP = "mcp"
    CARRIED = "carried"  # brought from the joiner's own list when they joined


class ShoppingItem(BaseModel):
    id: str
    food_id: str | None = None
    text: str = Field(min_length=1, max_length=80)
    section: str = OTHER_SECTION
    amounts: dict[Unit, float] = Field(default_factory=dict)  # empty: «leche», with no quantity
    checked: bool = False
    checked_by: str | None = None
    checked_at: datetime | None = None
    added_by: str | None = None  # uid; None once that member has left (shown as «antiguo miembro»)
    added_at: datetime
    updated_at: datetime
    source: ItemSource = ItemSource.CHAT


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()


def item_id(food_id: str | None, text: str) -> str:
    """The food id, or a slug of the free text: the same thing added twice is one line."""
    if food_id:
        return food_id
    slug = re.sub(r"[^a-z0-9]+", "_", _plain(text)).strip("_")[:50]
    if not slug:
        raise ShoppingError("el artículo necesita un nombre")
    return "txt_" + slug


def to_amount(quantity: float, unit: str) -> tuple[Unit, float]:
    """«2 litros» -> (ml, 2000). Unknown units are rejected instead of guessed."""
    key = _plain(unit).strip().rstrip(".")
    if key not in UNIT_ALIASES:
        known = ", ".join(sorted({u.value for u in Unit}))
        raise ShoppingError(f"unidad desconocida «{unit}»: usa {known}, kg o litros")
    if quantity <= 0:
        raise ShoppingError("la cantidad tiene que ser mayor que cero")
    kind, factor = UNIT_ALIASES[key]
    return kind, quantity * factor


def add_amounts(current: dict[Unit, float], extra: dict[Unit, float]) -> dict[Unit, float]:
    total = dict(current)
    for unit, value in extra.items():
        total[unit] = round(total.get(unit, 0) + value, 3)
        if total[unit] > MAX_AMOUNT[unit]:
            raise ShoppingError(f"{total[unit]:g} {unit.value} es demasiado para una lista de la compra")
    return total


def merge(existing: ShoppingItem | None, new: ShoppingItem) -> ShoppingItem:
    """What the list holds after adding `new`. A ticked item added again starts over, unticked."""
    if existing is None or existing.checked:
        added_at = existing.added_at if existing else new.added_at
        return new.model_copy(update={"added_at": added_at, "amounts": add_amounts({}, new.amounts)})
    return existing.model_copy(
        update={"amounts": add_amounts(existing.amounts, new.amounts), "updated_at": new.updated_at}
    )


def format_amounts(amounts: dict[Unit, float]) -> str:
    """«2 l + 1 paquete», for the list view and the agent. Computed here, never by the model."""
    parts = []
    for unit in (Unit.G, Unit.ML, Unit.UNIT, Unit.PACK):
        value = amounts.get(unit)
        if not value:
            continue
        if unit == Unit.G and value >= 1000:
            parts.append(f"{value / 1000:g} kg")
        elif unit == Unit.ML and value >= 1000:
            parts.append(f"{value / 1000:g} l")
        elif unit in (Unit.UNIT, Unit.PACK):
            label = unit.value if value == 1 else ("unidades" if unit == Unit.UNIT else "paquetes")
            parts.append(f"{value:g} {label}")
        else:
            parts.append(f"{value:g} {unit.value}")
    return " + ".join(parts)
