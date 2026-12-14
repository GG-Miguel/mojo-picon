"""Data access. Every method takes the UserContext and only touches `users/{ctx.uid}` (ADR-14), or the
household that `users/{ctx.uid}` points to, after checking that ctx.uid is one of its members.

There is no method that receives a uid or a household id from outside: a tool cannot read or write
another user's data, or another household's list, even if the model asks for it.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol

from mojo_picon.auth.context import UserContext
from mojo_picon.domain import Profile
from mojo_picon.domain.consent import Consent
from mojo_picon.domain.diary import DiaryEntry, Session
from mojo_picon.domain.food import Food
from mojo_picon.domain.household import Household, Invite
from mojo_picon.domain.household_recipe import HouseholdRecipe
from mojo_picon.domain.shopping import ShoppingItem


class Store(Protocol):
    async def get_profile(self, ctx: UserContext) -> Profile | None: ...

    async def save_profile(self, ctx: UserContext, profile: Profile) -> None: ...

    async def put_entry(self, ctx: UserContext, day: date, entry: DiaryEntry) -> None:
        """Create or replace an entry by id (idempotent: logging the same id twice does not duplicate)."""
        ...

    async def list_entries(self, ctx: UserContext, day: date) -> list[DiaryEntry]: ...

    async def get_products(self, ctx: UserContext) -> list[Food]: ...

    async def save_product(self, ctx: UserContext, product: Food) -> None: ...

    async def get_session(self, ctx: UserContext, session_id: str) -> Session | None: ...

    async def save_session(self, ctx: UserContext, session: Session) -> None: ...

    async def get_consent(self, ctx: UserContext) -> Consent | None: ...

    async def save_consent(self, ctx: UserContext, consent: Consent) -> None: ...

    async def delete_user(self, ctx: UserContext) -> None:
        """Everything of the user: profile, diary, products, sessions and consent (right to erasure).
        The user leaves their household first, as in `leave_household`."""
        ...

    # Household (specs/shared-household.md). The household is resolved from ctx.uid on every call and
    # membership is checked in the same transaction: no method receives a household id (ADR-14).

    async def get_household(self, ctx: UserContext) -> Household | None: ...

    async def setup_household(self, ctx: UserContext, name: str, display_name: str, now: datetime) -> Household:
        """Create the user's household, or rename it and set their display name if they have one."""
        ...

    async def create_invite(self, ctx: UserContext, code_hash: str, now: datetime) -> Invite:
        """Owner only; replaces any earlier invite of the household."""
        ...

    async def preview_invite(self, ctx: UserContext, code_hash: str, now: datetime) -> Household:
        """The household an invite leads to, if the user could join it (raises HouseholdError if not)."""
        ...

    async def join_household(self, ctx: UserContext, code_hash: str, display_name: str, now: datetime) -> Household:
        """Join with an invite: the joiner's pending items are carried over and their household of one ends."""
        ...

    async def leave_household(self, ctx: UserContext) -> None:
        """The last member leaving deletes the household; the others no longer see who added what."""
        ...

    async def remove_member(self, ctx: UserContext, member_uid: str) -> Household:
        """Owner only. `member_uid` is a target checked against the members, not an identity."""
        ...

    async def list_shopping(self, ctx: UserContext) -> list[ShoppingItem]: ...

    async def add_shopping_items(
        self, ctx: UserContext, items: list[ShoppingItem], now: datetime
    ) -> list[ShoppingItem]:
        """Merge by item id in one transaction. A user without a household gets a household of one."""
        ...

    async def check_shopping_item(
        self, ctx: UserContext, item_id: str, checked: bool, now: datetime
    ) -> ShoppingItem: ...

    async def remove_shopping_item(self, ctx: UserContext, item_id: str) -> None: ...

    async def clear_checked(self, ctx: UserContext) -> int: ...

    async def list_household_recipes(self, ctx: UserContext) -> list[HouseholdRecipe]:
        """The recipes of the user's household; [] without one."""
        ...

    async def save_household_recipe(self, ctx: UserContext, recipe: HouseholdRecipe, now: datetime) -> HouseholdRecipe:
        """Saved as added by the user (a household of one is created if needed, as for the list)."""
        ...

    async def delete_household_recipe(self, ctx: UserContext, recipe_id: str) -> None:
        """Only the member who added it, or the owner (HouseholdError otherwise)."""
        ...
