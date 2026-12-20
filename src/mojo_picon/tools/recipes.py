"""Mis recetas: dishes made of foods of the table, with their nutrients computed by code.

A recipe is a list of ingredients (food_id -> grams of the whole recipe) and a number of servings. Its
nutrients per 100 g and its allergens come from the ingredients in the food table, so the model never
writes a number for a recipe, as with any other food (Principles #1). As a Food, a recipe works with
search, logging, allergen checks and the number checker unchanged; `serving_g` lets the user log
«una ración». The library (data/recipes.yaml) is shared; a user's own recipes are stored with their
products (category «mis_recetas»), only after the user has confirmed the ingredients. Household recipes
(«recetas de casa», specs/shared-household.md) are stored as ingredients and servings, and turned into
a Food here each time they are read.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, Field

from mojo_picon.auth.context import UserContext
from mojo_picon.domain import Allergen, Food, Nutrients
from mojo_picon.domain.household_recipe import HOUSEHOLD_PREFIX, HouseholdRecipe
from mojo_picon.store.base import Store

DEFAULT_RECIPES = Path(__file__).resolve().parents[3] / "data" / "recipes.yaml"
MAX_INGREDIENTS = 20
MAX_SERVINGS = 12
MAX_RECIPE_G = 5000  # a whole recipe for a family; above this the grams are not credible
USER_PREFIX = "mireceta_"
CATEGORY = "recetas"
USER_CATEGORY = "mis_recetas"
HOUSEHOLD_CATEGORY = "recetas_casa"
MAX_STEPS = 10
MAX_STEP_CHARS = 200
MAX_URL_CHARS = 500


class RecipeError(ValueError):
    """The recipe cannot be built or saved; the message says why, for the model and the user."""


class Recipe(BaseModel):
    id: str
    nombre: str
    raciones: int = Field(gt=0, le=MAX_SERVINGS)
    ingredientes: dict[str, float]
    pasos: list[str] = []
    etiquetas: list[str] = []
    validado: bool = False


def to_food(recipe_id: str, name: str, servings: int, ingredients: dict[str, float], foods: dict[str, Food],
            category: str = CATEGORY, source: str = "receta (ingredientes de la tabla)") -> Food:  # fmt: skip
    """The recipe as a Food: nutrients per 100 g and allergens from its ingredients, one serving in grams."""
    if not ingredients:
        raise RecipeError("la receta necesita al menos un ingrediente")
    if len(ingredients) > MAX_INGREDIENTS:
        raise RecipeError(f"como mucho {MAX_INGREDIENTS} ingredientes")
    if not 0 < servings <= MAX_SERVINGS:
        raise RecipeError(f"las raciones deben estar entre 1 y {MAX_SERVINGS}")
    unknown = [f for f in ingredients if f not in foods]
    if unknown:
        raise RecipeError(f"ingredientes que no están en la tabla: {', '.join(unknown)}; búscalos con search_food")
    if any(g <= 0 for g in ingredients.values()):
        raise RecipeError("cada ingrediente necesita una cantidad en gramos mayor que 0")
    total = sum(ingredients.values())
    if total > MAX_RECIPE_G:
        raise RecipeError(f"la receta suma {total:g} g; como mucho {MAX_RECIPE_G} g")
    nutrients = Nutrients.zero()
    allergens: frozenset[Allergen] = frozenset()
    for food_id, grams in ingredients.items():
        nutrients = nutrients + foods[food_id].nutrients_for(grams)
        allergens |= foods[food_id].allergens
    return Food(
        id=recipe_id,
        name=" ".join(name.split())[:60],
        per_100g=nutrients.scaled(100 / total),
        allergens=allergens,
        max_portion_g=total,
        serving_g=round(total / servings, 1),
        category=category,
        source=source,
    )


@lru_cache(maxsize=2)
def _read(path: Path) -> tuple[Recipe, ...]:
    with path.open(encoding="utf-8") as f:
        return tuple(Recipe.model_validate(r) for r in yaml.safe_load(f))


def load_recipes(foods: dict[str, Food], path: Path = DEFAULT_RECIPES) -> dict[str, tuple[Recipe, Food]]:
    """The recipe library: id -> (recipe, its Food). Raises RecipeError if a recipe does not fit the table."""
    out = {}
    for recipe in _read(path):
        if recipe.id in out or recipe.id in foods:
            raise RecipeError(f"id de receta repetido: {recipe.id}")
        out[recipe.id] = (recipe, to_food(recipe.id, recipe.nombre, recipe.raciones, recipe.ingredientes, foods))
    return out


def _slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:40]
    if not slug:
        raise RecipeError("la receta necesita un nombre")
    return slug


def user_recipe_id(name: str) -> str:
    return USER_PREFIX + _slug(name)


def clean_steps(steps: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    """Preparation steps as saved: blank ones dropped, spaces collapsed, at most MAX_STEPS short steps."""
    out = tuple(" ".join(s.split()) for s in steps or () if s and s.strip())
    if len(out) > MAX_STEPS:
        raise RecipeError(f"como mucho {MAX_STEPS} pasos")
    if any(len(s) > MAX_STEP_CHARS for s in out):
        raise RecipeError(f"cada paso, como mucho {MAX_STEP_CHARS} caracteres")
    return out


def clean_source_url(url: str | None) -> str:
    """The link a recipe came from: https only, at most MAX_URL_CHARS. It is shown, never fetched."""
    url = (url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or len(url) > MAX_URL_CHARS or any(c.isspace() for c in url):
        raise RecipeError(f"el enlace debe empezar por https:// y tener como mucho {MAX_URL_CHARS} caracteres")
    return url


def build_user_recipe(name: str, servings: int, ingredients: dict[str, float], foods: dict[str, Food],
                      steps: list[str] | tuple[str, ...] | None = None, source_url: str = "") -> Food:  # fmt: skip
    """A user's own recipe as a Food, ready to store with their products. It keeps its ingredients,
    its steps and the link it came from."""
    food = to_food(user_recipe_id(name), name, servings, ingredients, foods, category=USER_CATEGORY,
                   source="receta del usuario (ingredientes de la tabla)")  # fmt: skip
    return food.model_copy(update={"ingredients": tuple(ingredients.items()), "steps": clean_steps(steps),
                                   "source_url": clean_source_url(source_url)})  # fmt: skip


def build_household_recipe(
    name: str,
    servings: int,
    ingredients: dict[str, float],
    foods: dict[str, Food],
    now: datetime,
    steps: list[str] | tuple[str, ...] | None = None,
    source_url: str = "",
) -> HouseholdRecipe:
    """A household recipe, checked against the table as any recipe (the store sets who added it)."""
    food = to_food(HOUSEHOLD_PREFIX + _slug(name), name, servings, ingredients, foods)
    return HouseholdRecipe(id=food.id, name=food.name, servings=servings, ingredients=dict(ingredients),
                           steps=clean_steps(steps), source_url=clean_source_url(source_url),
                           added_by=None, added_at=now)  # fmt: skip


def household_food(recipe: HouseholdRecipe, foods: dict[str, Food]) -> Food | None:
    """A household recipe as a Food, computed now from the table; None if an ingredient left the table."""
    try:
        return to_food(recipe.id, recipe.name, recipe.servings, recipe.ingredients, foods,
                       category=HOUSEHOLD_CATEGORY, source="receta de casa (ingredientes de la tabla)")  # fmt: skip
    except RecipeError:
        return None


@dataclass(frozen=True)
class CatalogEntry:
    """One recipe the user can see: where it comes from, its Food, and what only some kinds have."""

    kind: str  # "biblioteca" | "mia" | "casa"
    food: Food
    servings: int | None
    ingredients: dict[str, float]  # grams of the whole recipe; {} for an old personal recipe
    steps: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    household: HouseholdRecipe | None = None
    source_url: str = ""  # own and household recipes: where it came from (shown as a link, never fetched)


async def recipe_catalog(user: UserContext, store: Store, foods: dict[str, Food]) -> list[CatalogEntry]:
    """The library, the user's own recipes and their household's, as the agent and the app see them."""
    entries = [
        CatalogEntry("biblioteca", food, rec.raciones, dict(rec.ingredientes), tuple(rec.pasos), tuple(rec.etiquetas))
        for rec, food in load_recipes(foods).values()
    ]
    for product in await store.get_products(user):
        if product.category == USER_CATEGORY:
            servings = round(product.max_portion_g / product.serving_g) if product.serving_g else None
            entries.append(CatalogEntry("mia", product, servings, dict(product.ingredients), product.steps,
                                        ("mis recetas",), source_url=product.source_url))  # fmt: skip
    for recipe in await store.list_household_recipes(user):
        food = household_food(recipe, foods)
        if food is not None:
            entries.append(CatalogEntry("casa", food, recipe.servings, dict(recipe.ingredients), recipe.steps,
                                        ("de casa",), recipe, recipe.source_url))  # fmt: skip
    return entries


def matching(recipes: list[tuple[str, str, list[str]]], query: str) -> list[str]:
    """Ids of the recipes (id, name, tags) whose name or tags contain every word of the query."""

    def plain(text: str) -> str:
        return unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()

    words = [w for w in re.split(r"\W+", plain(query)) if len(w) > 2]
    hits = []
    for recipe_id, name, tags in recipes:
        text = plain(" ".join([name, *tags]).replace("_", " "))
        if all(w in text for w in words):
            hits.append(recipe_id)
    return hits
