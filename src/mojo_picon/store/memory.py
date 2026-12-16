"""In-memory Store for unit tests and local experiments. Same behaviour as FirestoreStore."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import date, datetime

from mojo_picon.auth.context import UserContext
from mojo_picon.domain import Profile
from mojo_picon.domain.consent import Consent
from mojo_picon.domain.diary import DiaryEntry, Session
from mojo_picon.domain.food import Food
from mojo_picon.domain.household import (
    INVITE_TTL,
    Household,
    HouseholdError,
    Invite,
    Member,
    MemberRole,
    check_can_invite,
    check_join,
    clean_name,
    new_household,
    require_member,
)
from mojo_picon.domain.household_recipe import HouseholdRecipe, check_delete, check_save
from mojo_picon.domain.shopping import MAX_ITEMS, ItemSource, ShoppingError, ShoppingItem, merge


class InMemoryStore:
    def __init__(self) -> None:
        self._profiles: dict[str, Profile] = {}
        self._entries: dict[tuple[str, date], dict[str, DiaryEntry]] = defaultdict(dict)
        self._sessions: dict[tuple[str, str], Session] = {}
        self._products: dict[str, dict[str, Food]] = defaultdict(dict)
        self._consents: dict[str, Consent] = {}
        self._households: dict[str, Household] = {}
        self._household_of: dict[str, str] = {}  # uid -> household id (users/{uid}/household/current)
        self._recipes: dict[str, dict[str, HouseholdRecipe]] = defaultdict(dict)  # household id -> recipes
        self._items: dict[str, dict[str, ShoppingItem]] = defaultdict(dict)
        self._invites: dict[str, Invite] = {}  # code hash -> invite
        self._lock = asyncio.Lock()  # stands in for Firestore transactions

    async def get_profile(self, ctx: UserContext) -> Profile | None:
        return self._profiles.get(ctx.uid)

    async def save_profile(self, ctx: UserContext, profile: Profile) -> None:
        self._profiles[ctx.uid] = profile

    async def put_entry(self, ctx: UserContext, day: date, entry: DiaryEntry) -> None:
        self._entries[(ctx.uid, day)][entry.id] = entry

    async def list_entries(self, ctx: UserContext, day: date) -> list[DiaryEntry]:
        return sorted(self._entries[(ctx.uid, day)].values(), key=lambda e: e.timestamp)

    async def get_products(self, ctx: UserContext) -> list[Food]:
        return sorted(self._products[ctx.uid].values(), key=lambda p: p.name)

    async def save_product(self, ctx: UserContext, product: Food) -> None:
        self._products[ctx.uid][product.id] = product

    async def get_session(self, ctx: UserContext, session_id: str) -> Session | None:
        return self._sessions.get((ctx.uid, session_id))

    async def save_session(self, ctx: UserContext, session: Session) -> None:
        self._sessions[(ctx.uid, session.id)] = session

    async def get_consent(self, ctx: UserContext) -> Consent | None:
        return self._consents.get(ctx.uid)

    async def save_consent(self, ctx: UserContext, consent: Consent) -> None:
        self._consents[ctx.uid] = consent

    async def delete_user(self, ctx: UserContext) -> None:
        await self.leave_household(ctx)
        self._profiles.pop(ctx.uid, None)
        self._consents.pop(ctx.uid, None)
        self._products.pop(ctx.uid, None)
        for key in [k for k in self._entries if k[0] == ctx.uid]:
            del self._entries[key]
        for key in [k for k in self._sessions if k[0] == ctx.uid]:
            del self._sessions[key]

    # Household

    def _current(self, uid: str) -> Household | None:
        household_id = self._household_of.get(uid)
        return self._households.get(household_id) if household_id else None

    def _member_household(self, uid: str) -> Household:
        return require_member(self._current(uid), uid)

    async def get_household(self, ctx: UserContext) -> Household | None:
        household = self._current(ctx.uid)
        return household if household and household.is_member(ctx.uid) else None

    async def setup_household(self, ctx: UserContext, name: str, display_name: str, now: datetime) -> Household:
        async with self._lock:
            household = await self.get_household(ctx)
            if household is None:
                household = new_household(ctx.uid, name, display_name, now)
            else:
                member = household.members[ctx.uid].model_copy(update={"display_name": clean_name(display_name, 40)})
                household = household.model_copy(
                    update={
                        "name": clean_name(name, 60) or household.name,
                        "members": {**household.members, ctx.uid: member},
                    }
                )
            self._households[household.id] = household
            self._household_of[ctx.uid] = household.id
            return household

    async def create_invite(self, ctx: UserContext, code_hash: str, now: datetime) -> Invite:
        async with self._lock:
            household = check_can_invite(self._current(ctx.uid), ctx.uid)
            for key in [k for k, v in self._invites.items() if v.household_id == household.id]:
                del self._invites[key]
            invite = Invite(
                code_hash=code_hash,
                household_id=household.id,
                created_by=ctx.uid,
                created_at=now,
                expires_at=now + INVITE_TTL,
            )
            self._invites[code_hash] = invite
            return invite

    def _join_target(self, ctx: UserContext, code_hash: str, now: datetime) -> tuple[Household, Invite]:
        invite = self._invites.get(code_hash)
        target = self._households.get(invite.household_id) if invite else None
        return check_join(target, invite, ctx.uid, self._current(ctx.uid), now), invite  # type: ignore[return-value]

    async def preview_invite(self, ctx: UserContext, code_hash: str, now: datetime) -> Household:
        async with self._lock:
            return self._join_target(ctx, code_hash, now)[0]

    async def join_household(self, ctx: UserContext, code_hash: str, display_name: str, now: datetime) -> Household:
        async with self._lock:
            target, invite = self._join_target(ctx, code_hash, now)
            old = self._current(ctx.uid)
            carried = [i for i in self._items[old.id].values() if not i.checked] if old else []
            items = self._items[target.id]
            if len({*items, *(i.id for i in carried)}) > MAX_ITEMS:
                raise HouseholdError("las dos listas juntas superan el máximo de artículos")
            for item in carried:
                items[item.id] = merge(items.get(item.id), item.model_copy(update={"source": ItemSource.CARRIED}))
            if old:
                self._delete_household(old.id)
            member = Member(
                uid=ctx.uid, role=MemberRole.MEMBER, display_name=clean_name(display_name, 40), joined_at=now
            )
            target = target.model_copy(update={"members": {**target.members, ctx.uid: member}})
            self._households[target.id] = target
            self._household_of[ctx.uid] = target.id
            self._invites[code_hash] = invite.model_copy(update={"used_by": ctx.uid})
            return target

    def _delete_household(self, household_id: str) -> None:
        self._households.pop(household_id, None)
        self._items.pop(household_id, None)
        self._recipes.pop(household_id, None)
        for key in [k for k, v in self._invites.items() if v.household_id == household_id]:
            del self._invites[key]
        for uid in [u for u, h in self._household_of.items() if h == household_id]:
            del self._household_of[uid]

    def _remove(self, household: Household, uid: str) -> Household | None:
        self._household_of.pop(uid, None)
        remaining = household.without(uid)
        if not remaining.members:
            self._delete_household(household.id)
            return None
        self._households[household.id] = remaining
        items = self._items[household.id]
        for item_id, item in items.items():
            update = {}
            if item.added_by == uid:
                update["added_by"] = None
            if item.checked_by == uid:
                update["checked_by"] = None
            if update:
                items[item_id] = item.model_copy(update=update)
        recipes = self._recipes[household.id]
        for recipe_id, recipe in recipes.items():
            if recipe.added_by == uid:
                recipes[recipe_id] = recipe.model_copy(update={"added_by": None})
        return remaining

    async def leave_household(self, ctx: UserContext) -> None:
        async with self._lock:
            household = self._current(ctx.uid)
            if household is None or not household.is_member(ctx.uid):
                self._household_of.pop(ctx.uid, None)
                return
            self._remove(household, ctx.uid)

    async def remove_member(self, ctx: UserContext, member_uid: str) -> Household:
        async with self._lock:
            household = self._member_household(ctx.uid)
            if household.owner() != ctx.uid:
                raise HouseholdError("solo quien creó el hogar puede quitar a alguien")
            if member_uid == ctx.uid or not household.is_member(member_uid):
                raise HouseholdError("esa persona no es otro miembro de tu hogar")
            remaining = self._remove(household, member_uid)
            assert remaining is not None  # the owner stays
            return remaining

    async def list_shopping(self, ctx: UserContext) -> list[ShoppingItem]:
        household = await self.get_household(ctx)
        if household is None:
            return []
        return sorted(self._items[household.id].values(), key=lambda i: (i.section, i.text.lower()))

    async def add_shopping_items(
        self, ctx: UserContext, items: list[ShoppingItem], now: datetime
    ) -> list[ShoppingItem]:
        async with self._lock:
            household = self._current(ctx.uid)
            if household is None:
                household = new_household(ctx.uid, "", "", now)
                self._households[household.id] = household
                self._household_of[ctx.uid] = household.id
            household = require_member(household, ctx.uid)
            stored = self._items[household.id]
            if len({*stored, *(i.id for i in items)}) > MAX_ITEMS:
                raise ShoppingError(f"la lista ya tiene {MAX_ITEMS} artículos")
            saved = []
            for item in items:
                stored[item.id] = merge(stored.get(item.id), item.model_copy(update={"added_by": ctx.uid}))
                saved.append(stored[item.id])
            return saved

    async def check_shopping_item(self, ctx: UserContext, item_id: str, checked: bool, now: datetime) -> ShoppingItem:
        async with self._lock:
            household = self._member_household(ctx.uid)
            item = self._items[household.id].get(item_id)
            if item is None:
                raise ShoppingError("ese artículo no está en la lista")
            item = item.model_copy(
                update={
                    "checked": checked,
                    "checked_by": ctx.uid if checked else None,
                    "checked_at": now if checked else None,
                    "updated_at": now,
                }
            )
            self._items[household.id][item_id] = item
            return item

    async def remove_shopping_item(self, ctx: UserContext, item_id: str) -> None:
        async with self._lock:
            household = self._member_household(ctx.uid)
            if self._items[household.id].pop(item_id, None) is None:
                raise ShoppingError("ese artículo no está en la lista")

    async def clear_checked(self, ctx: UserContext) -> int:
        async with self._lock:
            household = self._member_household(ctx.uid)
            items = self._items[household.id]
            done = [k for k, v in items.items() if v.checked]
            for key in done:
                del items[key]
            return len(done)

    async def list_household_recipes(self, ctx: UserContext) -> list[HouseholdRecipe]:
        household = await self.get_household(ctx)
        if household is None:
            return []
        return sorted(self._recipes[household.id].values(), key=lambda r: r.name.lower())

    async def save_household_recipe(self, ctx: UserContext, recipe: HouseholdRecipe, now: datetime) -> HouseholdRecipe:
        async with self._lock:
            household = self._current(ctx.uid)
            if household is None:
                household = new_household(ctx.uid, "", "", now)
                self._households[household.id] = household
                self._household_of[ctx.uid] = household.id
            household = require_member(household, ctx.uid)
            recipes = self._recipes[household.id]
            check_save(household, recipes, recipe, ctx.uid)
            saved = recipe.model_copy(update={"added_by": ctx.uid, "added_at": now})
            recipes[saved.id] = saved
            return saved

    async def delete_household_recipe(self, ctx: UserContext, recipe_id: str) -> None:
        async with self._lock:
            household = self._member_household(ctx.uid)
            recipes = self._recipes[household.id]
            check_delete(household, recipes.get(recipe_id), ctx.uid)
            del recipes[recipe_id]
