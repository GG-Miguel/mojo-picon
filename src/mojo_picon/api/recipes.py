"""REST routes of the recipe book («Recetas»): the library, the user's own recipes and their household's.

Every figure on a card (grams per serving, kcal and macros of a serving, allergens) is computed here
from the food table by code, as in the agent's tools (Principles #1). Recipes are saved by chatting with
Mojo, after one confirmation (UC-12); here a household recipe can only be deleted, by the member who
added it or by the household's owner. The user comes from the verified token (ADR-14).

No `from __future__ import annotations` here: FastAPI resolves the annotations at runtime.
"""

from collections.abc import Callable, Mapping
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from mojo_picon.auth import UserContext
from mojo_picon.domain.food import Food
from mojo_picon.domain.household_recipe import can_delete
from mojo_picon.store.base import Store
from mojo_picon.tools.recipes import CatalogEntry, recipe_catalog


class Ingredient(BaseModel):
    name: str
    grams: int  # per serving


class Serving(BaseModel):
    grams: float
    kcal: int
    protein_g: float
    carbs_g: float
    fat_g: float


class RecipeCard(BaseModel):
    id: str
    kind: str  # biblioteca | mia | casa
    name: str
    servings: int | None
    serving: Serving | None
    allergens: list[str]
    my_allergens: list[str]  # the ones in the user's profile: the app flags them
    ingredients: list[Ingredient]
    steps: list[str]
    tags: list[str]
    source_url: str | None = None  # where the recipe came from (a YouTube video…): a link, never fetched
    added_by: str | None = None  # household recipes: a member's display name, or «antiguo miembro»
    can_delete: bool = False


class RecipeBook(BaseModel):
    recipes: list[RecipeCard]


def _card(entry: CatalogEntry, foods: Mapping[str, Food], mine: frozenset, household, uid: str) -> RecipeCard:
    food = entry.food
    serving = None
    if food.serving_g:
        n = food.nutrients_for(food.serving_g)
        serving = Serving(grams=food.serving_g, kcal=round(n.kcal), protein_g=round(n.protein_g, 1),
                          carbs_g=round(n.carbs_g, 1), fat_g=round(n.fat_g, 1))  # fmt: skip
    per = entry.servings or 1
    ingredients = [
        Ingredient(name=foods[f].name, grams=round(g / per)) for f, g in entry.ingredients.items() if f in foods
    ]
    card = RecipeCard(
        id=food.id,
        kind=entry.kind,
        name=food.name,
        servings=entry.servings,
        serving=serving,
        allergens=sorted(a.value for a in food.allergens),
        my_allergens=sorted(a.value for a in food.allergens & mine),
        ingredients=ingredients,
        steps=list(entry.steps),
        tags=list(entry.tags),
        source_url=entry.source_url or None,
    )
    if entry.household is not None and household is not None:
        author = household.members.get(entry.household.added_by or "")
        card.added_by = author.display_name if author else "antiguo miembro"
        card.can_delete = can_delete(household, entry.household, uid)
    return card


def recipes_router(store: Store, foods: Mapping[str, Food], user_dependency: Callable) -> APIRouter:
    router = APIRouter(tags=["recipes"])
    User = Annotated[UserContext, Depends(user_dependency)]

    @router.get("/recipes")
    async def recipe_book(user: User) -> RecipeBook:
        profile = await store.get_profile(user)
        mine = profile.allergens if profile else frozenset()
        household = await store.get_household(user)
        catalog = await recipe_catalog(user, store, dict(foods))
        return RecipeBook(recipes=[_card(e, foods, mine, household, user.uid) for e in catalog])

    @router.delete("/household/recipes/{recipe_id}")
    async def delete_household_recipe(user: User, recipe_id: str) -> dict:
        await store.delete_household_recipe(user, recipe_id)
        return {"removed": recipe_id}

    return router
