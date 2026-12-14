"""Firestore implementation of the Store (database `mojopicon`, europe-west1).

Layout (specs: data model):
    users/{uid}/profile/current
    users/{uid}/days/{YYYY-MM-DD}/entries/{entry_id}
    users/{uid}/sessions/{session_id}
    users/{uid}/products/{food_id}
    users/{uid}/consent/current
    users/{uid}/household/current          {household_id}: the user's household (specs/shared-household.md)
    households/{hid}                        name, created_at, created_by, members {uid: member}
    households/{hid}/items/{item_id}        the shopping list
    households/{hid}/recipes/{recipe_id}    household recipes: ingredients and servings, never numbers
    household_invites/{code_hash}           single-use invitations (only the hash of the code)
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from pydantic import TypeAdapter

from mojo_picon.auth.context import UserContext
from mojo_picon.domain import Goal, Profile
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
from mojo_picon.domain.profile import MAX_WEEKLY_GAIN_KG
from mojo_picon.domain.shopping import MAX_ITEMS, ItemSource, ShoppingError, ShoppingItem, merge

if TYPE_CHECKING:
    from google.cloud.firestore import AsyncClient, AsyncDocumentReference

DEFAULT_DATABASE = "mojopicon"
_ENTRY = TypeAdapter(DiaryEntry)


class FirestoreStore:
    def __init__(self, client: AsyncClient):
        self._db = client

    @classmethod
    def connect(cls, project_id: str, database: str = DEFAULT_DATABASE) -> FirestoreStore:
        """Uses Application Default Credentials, or the emulator if FIRESTORE_EMULATOR_HOST is set."""
        from google.cloud.firestore import AsyncClient

        return cls(AsyncClient(project=project_id, database=database))

    def _user(self, ctx: UserContext) -> AsyncDocumentReference:
        return self._db.collection("users").document(ctx.uid)

    async def get_profile(self, ctx: UserContext) -> Profile | None:
        snapshot = await self._user(ctx).collection("profile").document("current").get()
        if not snapshot.exists:
            return None
        data = snapshot.to_dict()
        if data.get("goal") == Goal.GAIN and data.get("weekly_rate_kg", 0) > MAX_WEEKLY_GAIN_KG:
            data["weekly_rate_kg"] = MAX_WEEKLY_GAIN_KG  # saved before the gain limit existed
        return Profile.model_validate(data)

    async def save_profile(self, ctx: UserContext, profile: Profile) -> None:
        await self._user(ctx).collection("profile").document("current").set(profile.model_dump(mode="json"))

    async def get_products(self, ctx: UserContext) -> list[Food]:
        docs = self._user(ctx).collection("products").stream()
        return sorted([Food.model_validate(d.to_dict()) async for d in docs], key=lambda p: p.name)

    async def save_product(self, ctx: UserContext, product: Food) -> None:
        await self._user(ctx).collection("products").document(product.id).set(product.model_dump(mode="json"))

    async def put_entry(self, ctx: UserContext, day: date, entry: DiaryEntry) -> None:
        ref = self._user(ctx).collection("days").document(day.isoformat()).collection("entries").document(entry.id)
        await ref.set(entry.model_dump(mode="json"))

    async def list_entries(self, ctx: UserContext, day: date) -> list[DiaryEntry]:
        entries = self._user(ctx).collection("days").document(day.isoformat()).collection("entries")
        found = [_ENTRY.validate_python(snapshot.to_dict()) async for snapshot in entries.stream()]
        return sorted(found, key=lambda e: e.timestamp)

    async def get_session(self, ctx: UserContext, session_id: str) -> Session | None:
        snapshot = await self._user(ctx).collection("sessions").document(session_id).get()
        return Session.model_validate(snapshot.to_dict()) if snapshot.exists else None

    async def save_session(self, ctx: UserContext, session: Session) -> None:
        await self._user(ctx).collection("sessions").document(session.id).set(session.model_dump(mode="json"))

    async def get_consent(self, ctx: UserContext) -> Consent | None:
        snapshot = await self._user(ctx).collection("consent").document("current").get()
        return Consent.model_validate(snapshot.to_dict()) if snapshot.exists else None

    async def save_consent(self, ctx: UserContext, consent: Consent) -> None:
        await self._user(ctx).collection("consent").document("current").set(consent.model_dump(mode="json"))

    async def delete_user(self, ctx: UserContext) -> None:
        # Leave the household first (the shared list keeps no trace of who the user was), then the user
        # document and every subcollection under it (profile, days and entries, products, sessions,
        # consent, household pointer): nothing of the user stays in Firestore.
        await self.leave_household(ctx)
        await self._db.recursive_delete(self._user(ctx))

    # Household. Every shared read or write runs in a transaction that reads the user's pointer and the
    # household document and checks membership before touching anything (ADR-14).

    def _pointer(self, uid: str) -> AsyncDocumentReference:
        return self._db.collection("users").document(uid).collection("household").document("current")

    def _household(self, household_id: str) -> AsyncDocumentReference:
        return self._db.collection("households").document(household_id)

    def _invite(self, code_hash: str) -> AsyncDocumentReference:
        return self._db.collection("household_invites").document(code_hash)

    async def _read_current(self, uid: str, transaction=None) -> Household | None:
        pointer = await self._pointer(uid).get(transaction=transaction)
        if not pointer.exists:
            return None
        snapshot = await self._household(pointer.get("household_id")).get(transaction=transaction)
        return _household_from(snapshot) if snapshot.exists else None

    async def _read_items(self, household_id: str, ids, transaction) -> dict[str, ShoppingItem]:
        items = self._household(household_id).collection("items")
        found = {}
        for item_id in ids:
            snapshot = await items.document(item_id).get(transaction=transaction)
            if snapshot.exists:
                found[item_id] = ShoppingItem.model_validate(snapshot.to_dict())
        return found

    async def _all_items(self, household_id: str, transaction=None) -> list[ShoppingItem]:
        stream = self._household(household_id).collection("items").stream(transaction=transaction)
        return [ShoppingItem.model_validate(s.to_dict()) async for s in stream]

    async def _all_recipes(self, household_id: str, transaction=None) -> list[HouseholdRecipe]:
        stream = self._household(household_id).collection("recipes").stream(transaction=transaction)
        return [HouseholdRecipe.model_validate(s.to_dict()) async for s in stream]

    async def _run(self, work):
        """A transaction retried on contention. Both members adding at once is normal, and the
        Firestore emulator aborted 6 concurrent adds after the default 5 attempts (2026-12-13)."""
        from google.cloud.firestore import async_transactional

        return await async_transactional(work)(self._db.transaction(max_attempts=TRANSACTION_ATTEMPTS))

    async def get_household(self, ctx: UserContext) -> Household | None:
        household = await self._read_current(ctx.uid)
        return household if household and household.is_member(ctx.uid) else None

    async def setup_household(self, ctx: UserContext, name: str, display_name: str, now: datetime) -> Household:
        async def work(transaction):
            household = await self._read_current(ctx.uid, transaction)
            if household is None or not household.is_member(ctx.uid):
                household = new_household(ctx.uid, name, display_name, now)
            else:
                member = household.members[ctx.uid].model_copy(update={"display_name": clean_name(display_name, 40)})
                household = household.model_copy(
                    update={
                        "name": clean_name(name, 60) or household.name,
                        "members": {**household.members, ctx.uid: member},
                    }
                )
            transaction.set(self._household(household.id), _household_data(household))
            transaction.set(self._pointer(ctx.uid), {"household_id": household.id})
            return household

        return await self._run(work)

    async def create_invite(self, ctx: UserContext, code_hash: str, now: datetime) -> Invite:
        household = check_can_invite(await self._read_current(ctx.uid), ctx.uid)
        earlier = self._db.collection("household_invites").where("household_id", "==", household.id)
        async for snapshot in earlier.stream():
            await snapshot.reference.delete()
        invite = Invite(
            code_hash=code_hash,
            household_id=household.id,
            created_by=ctx.uid,
            created_at=now,
            expires_at=now + INVITE_TTL,
        )

        async def work(transaction):
            # Membership and ownership checked again inside the transaction that writes the invite
            check_can_invite(await self._read_current(ctx.uid, transaction), ctx.uid)
            transaction.set(self._invite(code_hash), invite.model_dump(mode="json"))
            return invite

        return await self._run(work)

    async def _join_target(self, ctx, code_hash, now, transaction):
        snapshot = await self._invite(code_hash).get(transaction=transaction)
        invite = Invite.model_validate(snapshot.to_dict()) if snapshot.exists else None
        target = None
        if invite:
            target_snapshot = await self._household(invite.household_id).get(transaction=transaction)
            target = _household_from(target_snapshot) if target_snapshot.exists else None
        current = await self._read_current(ctx.uid, transaction)
        return check_join(target, invite, ctx.uid, current, now), invite, current

    async def preview_invite(self, ctx: UserContext, code_hash: str, now: datetime) -> Household:
        return (await self._join_target(ctx, code_hash, now, None))[0]

    async def join_household(self, ctx: UserContext, code_hash: str, display_name: str, now: datetime) -> Household:
        async def work(transaction):
            target, _invite, old = await self._join_target(ctx, code_hash, now, transaction)
            carried = [i for i in await self._all_items(old.id, transaction) if not i.checked] if old else []
            target_items = await self._all_items(target.id, transaction)
            existing = {i.id: i for i in target_items}
            if len({*existing, *(i.id for i in carried)}) > MAX_ITEMS:
                raise HouseholdError("las dos listas juntas superan el máximo de artículos")
            items = self._household(target.id).collection("items")
            for item in carried:
                merged = merge(existing.get(item.id), item.model_copy(update={"source": ItemSource.CARRIED}))
                transaction.set(items.document(item.id), merged.model_dump(mode="json"))
            member = Member(
                uid=ctx.uid, role=MemberRole.MEMBER, display_name=clean_name(display_name, 40), joined_at=now
            )
            joined = target.model_copy(update={"members": {**target.members, ctx.uid: member}})
            transaction.set(self._household(target.id), _household_data(joined))
            transaction.set(self._pointer(ctx.uid), {"household_id": target.id})
            transaction.update(self._invite(code_hash), {"used_by": ctx.uid})
            return joined, old

        joined, old = await self._run(work)
        if old is not None:
            await self._delete_household(old.id)  # the joiner's household of one, already left by the pointer
        return joined

    async def _delete_household(self, household_id: str) -> None:
        invites = self._db.collection("household_invites").where("household_id", "==", household_id)
        async for snapshot in invites.stream():
            await snapshot.reference.delete()
        await self._db.recursive_delete(self._household(household_id))

    async def leave_household(self, ctx: UserContext) -> None:
        async def work(transaction):
            household = await self._read_current(ctx.uid, transaction)
            if household is None or not household.is_member(ctx.uid):
                transaction.delete(self._pointer(ctx.uid))
                return None, None
            # All reads (household, items) happen before any write, as Firestore transactions require
            items = await self._all_items(household.id, transaction)
            recipes = await self._all_recipes(household.id, transaction)
            remaining = household.without(ctx.uid)
            transaction.delete(self._pointer(ctx.uid))
            if not remaining.members:
                return household.id, None
            transaction.set(self._household(household.id), _household_data(remaining))
            _scrub(transaction, self._household(household.id).collection("items"), items, ctx.uid)
            _scrub_recipes(transaction, self._household(household.id).collection("recipes"), recipes, ctx.uid)
            return None, remaining

        deleted, _ = await self._run(work)
        if deleted:
            await self._delete_household(deleted)

    async def remove_member(self, ctx: UserContext, member_uid: str) -> Household:
        async def work(transaction):
            household = require_member(await self._read_current(ctx.uid, transaction), ctx.uid)
            if household.owner() != ctx.uid:
                raise HouseholdError("solo quien creó el hogar puede quitar a alguien")
            if member_uid == ctx.uid or not household.is_member(member_uid):
                raise HouseholdError("esa persona no es otro miembro de tu hogar")
            items = await self._all_items(household.id, transaction)
            recipes = await self._all_recipes(household.id, transaction)
            remaining = household.without(member_uid)
            transaction.delete(self._pointer(member_uid))
            transaction.set(self._household(household.id), _household_data(remaining))
            _scrub(transaction, self._household(household.id).collection("items"), items, member_uid)
            _scrub_recipes(transaction, self._household(household.id).collection("recipes"), recipes, member_uid)
            return remaining

        return await self._run(work)

    async def list_shopping(self, ctx: UserContext) -> list[ShoppingItem]:
        household = await self.get_household(ctx)
        if household is None:
            return []
        return sorted(await self._all_items(household.id), key=lambda i: (i.section, i.text.lower()))

    async def add_shopping_items(
        self, ctx: UserContext, items: list[ShoppingItem], now: datetime
    ) -> list[ShoppingItem]:
        async def work(transaction):
            household = await self._read_current(ctx.uid, transaction)
            created = household is None
            if created:
                household = new_household(ctx.uid, "", "", now)
            household = require_member(household, ctx.uid)
            existing = {} if created else {i.id: i for i in await self._all_items(household.id, transaction)}
            if len({*existing, *(i.id for i in items)}) > MAX_ITEMS:
                raise ShoppingError(f"la lista ya tiene {MAX_ITEMS} artículos")
            if created:
                transaction.set(self._household(household.id), _household_data(household))
                transaction.set(self._pointer(ctx.uid), {"household_id": household.id})
            refs = self._household(household.id).collection("items")
            saved = []
            for item in items:
                merged = merge(existing.get(item.id), item.model_copy(update={"added_by": ctx.uid}))
                existing[item.id] = merged
                transaction.set(refs.document(item.id), merged.model_dump(mode="json"))
                saved.append(merged)
            return saved

        return await self._run(work)

    async def check_shopping_item(self, ctx: UserContext, item_id: str, checked: bool, now: datetime) -> ShoppingItem:
        async def work(transaction):
            household = require_member(await self._read_current(ctx.uid, transaction), ctx.uid)
            item = (await self._read_items(household.id, [item_id], transaction)).get(item_id)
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
            transaction.set(
                self._household(household.id).collection("items").document(item_id), item.model_dump(mode="json")
            )
            return item

        return await self._run(work)

    async def remove_shopping_item(self, ctx: UserContext, item_id: str) -> None:
        async def work(transaction):
            household = require_member(await self._read_current(ctx.uid, transaction), ctx.uid)
            if not (await self._read_items(household.id, [item_id], transaction)):
                raise ShoppingError("ese artículo no está en la lista")
            transaction.delete(self._household(household.id).collection("items").document(item_id))

        await self._run(work)

    async def clear_checked(self, ctx: UserContext) -> int:
        async def work(transaction):
            household = require_member(await self._read_current(ctx.uid, transaction), ctx.uid)
            done = [i for i in await self._all_items(household.id, transaction) if i.checked]
            for item in done:
                transaction.delete(self._household(household.id).collection("items").document(item.id))
            return len(done)

        return await self._run(work)

    async def list_household_recipes(self, ctx: UserContext) -> list[HouseholdRecipe]:
        household = await self.get_household(ctx)
        if household is None:
            return []
        return sorted(await self._all_recipes(household.id), key=lambda r: r.name.lower())

    async def save_household_recipe(self, ctx: UserContext, recipe: HouseholdRecipe, now: datetime) -> HouseholdRecipe:
        async def work(transaction):
            household = await self._read_current(ctx.uid, transaction)
            created = household is None
            if created:
                household = new_household(ctx.uid, "", "", now)
            household = require_member(household, ctx.uid)
            existing = {} if created else {r.id: r for r in await self._all_recipes(household.id, transaction)}
            check_save(household, existing, recipe, ctx.uid)
            if created:
                transaction.set(self._household(household.id), _household_data(household))
                transaction.set(self._pointer(ctx.uid), {"household_id": household.id})
            saved = recipe.model_copy(update={"added_by": ctx.uid, "added_at": now})
            transaction.set(
                self._household(household.id).collection("recipes").document(saved.id), saved.model_dump(mode="json")
            )
            return saved

        return await self._run(work)

    async def delete_household_recipe(self, ctx: UserContext, recipe_id: str) -> None:
        async def work(transaction):
            household = require_member(await self._read_current(ctx.uid, transaction), ctx.uid)
            ref = self._household(household.id).collection("recipes").document(recipe_id)
            snapshot = await ref.get(transaction=transaction)
            recipe = HouseholdRecipe.model_validate(snapshot.to_dict()) if snapshot.exists else None
            check_delete(household, recipe, ctx.uid)
            transaction.delete(ref)

        await self._run(work)


TRANSACTION_ATTEMPTS = 15


def _household_data(household: Household) -> dict:
    return household.model_dump(mode="json", exclude={"id"})


def _household_from(snapshot) -> Household:
    return Household.model_validate({**snapshot.to_dict(), "id": snapshot.id})


def _scrub(transaction, items_ref, items: list[ShoppingItem], uid: str) -> None:
    """A member who leaves is no longer named on the list (shown as «antiguo miembro»)."""
    for item in items:
        update = {}
        if item.added_by == uid:
            update["added_by"] = None
        if item.checked_by == uid:
            update["checked_by"] = None
        if update:
            transaction.update(items_ref.document(item.id), update)


def _scrub_recipes(transaction, recipes_ref, recipes: list[HouseholdRecipe], uid: str) -> None:
    """The recipes a leaving member added stay in the household, as «antiguo miembro»."""
    for recipe in recipes:
        if recipe.added_by == uid:
            transaction.update(recipes_ref.document(recipe.id), {"added_by": None})
