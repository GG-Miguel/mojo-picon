"""Household recipes («recetas de casa»): recipes saved for every member of a household.

A household recipe stores its ingredients (food_id -> grams of the whole recipe) and its servings,
never numbers: its nutrients and allergens are computed from the food table by code each time it is
read (tools/recipes.py), so a correction in the table reaches every saved recipe. It records who added
it; that member or the household's owner can delete it. When a member leaves, the recipes they added
stay, shown as «antiguo miembro» (`added_by` None). Specs: shared-household.md, «Household recipes».
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from mojo_picon.domain.household import Household, HouseholdError

MAX_HOUSEHOLD_RECIPES = 100  # provisional (specs: limits)
HOUSEHOLD_PREFIX = "casa_"


class HouseholdRecipe(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    servings: int = Field(gt=0)
    ingredients: dict[str, float]
    steps: tuple[str, ...] = ()  # preparation steps, written for Mojo Picón (never copied from a source)
    source_url: str = ""  # where the recipe came from (a YouTube video, a web page): shown, never fetched
    added_by: str | None  # uid; None once that member has left
    added_at: datetime


def can_delete(household: Household, recipe: HouseholdRecipe, uid: str) -> bool:
    """The member who added it, or the household's owner."""
    return recipe.added_by == uid or household.owner() == uid


def check_save(household: Household, existing: dict[str, HouseholdRecipe], recipe: HouseholdRecipe, uid: str) -> None:
    """A recipe with the same name may only be replaced by whoever could delete it; and at most 100."""
    old = existing.get(recipe.id)
    if old is not None and not can_delete(household, old, uid):
        raise HouseholdError("ya hay una receta de casa con ese nombre; ponle otro")
    if old is None and len(existing) >= MAX_HOUSEHOLD_RECIPES:
        raise HouseholdError(f"el hogar ya tiene {MAX_HOUSEHOLD_RECIPES} recetas")


def check_delete(household: Household, recipe: HouseholdRecipe | None, uid: str) -> None:
    if recipe is None:
        raise HouseholdError("esa receta no está en las recetas de casa")
    if not can_delete(household, recipe, uid):
        raise HouseholdError("solo quien añadió la receta, o quien creó el hogar, puede borrarla")
