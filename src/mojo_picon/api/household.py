"""REST routes of the household and its shopping list (UC-13, UC-08 amended; specs/shared-household.md).

Creating, inviting, joining, leaving and removing are only possible here, never through the agent's
tools or MCP: a prompt injection has nothing to call (ADR-27 proposal). Every route takes the user from
the verified token and requires the accepted terms, as the rest of the API.

No `from __future__ import annotations` here: FastAPI resolves the annotations at runtime.
"""

import time
from collections import defaultdict, deque
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from mojo_picon.auth import UserContext
from mojo_picon.domain.food import Food
from mojo_picon.domain.household import Household, HouseholdError, NotMemberError, code_hash, new_code
from mojo_picon.domain.shopping import ItemSource, ShoppingError
from mojo_picon.store.base import Store
from mojo_picon.tools import shopping
from mojo_picon.tools.food_search import FoodIndex
from mojo_picon.tools.shopping import ShoppingLine, ShoppingListView, ShoppingRequest

JOIN_ATTEMPTS_PER_MINUTE = 5  # with 40-bit codes, guessing one is out of reach


class HouseholdRequest(BaseModel):
    name: str = Field(default="", max_length=60)
    display_name: str = Field(min_length=1, max_length=40)


class JoinRequest(BaseModel):
    code: str = Field(min_length=4, max_length=24)
    display_name: str = Field(default="", max_length=40)
    confirm: bool = False  # false: only show what the code leads to


class ItemsRequest(BaseModel):
    items: list[ShoppingRequest] = Field(min_length=1, max_length=shopping.MAX_PER_CALL)


class CheckRequest(BaseModel):
    checked: bool = True


def household_json(household: Household | None, uid: str) -> dict:
    if household is None:
        return {"household": None}
    return {
        "household": {
            "name": household.name,
            "my_role": household.members[uid].role,
            "full": household.is_full(),
            "members": [
                {"uid": m.uid, "display_name": m.display_name, "role": m.role, "me": m.uid == uid}
                for m in household.ordered_members()
            ],
        }
    }


class _JoinLimiter:
    def __init__(self, per_minute: int):
        self._per_minute = per_minute
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, uid: str) -> None:
        now, hits = time.monotonic(), self._hits[uid]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= self._per_minute:
            raise HTTPException(status_code=429, detail="demasiados intentos; prueba dentro de un minuto")
        hits.append(now)


def add_household_errors(app: FastAPI) -> None:
    """Not a member -> 403; anything else the user can fix -> 409, with the Spanish message."""

    @app.exception_handler(NotMemberError)
    async def not_member(request: Request, exc: NotMemberError) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(HouseholdError)
    async def household_error(request: Request, exc: HouseholdError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ShoppingError)
    async def shopping_error(request: Request, exc: ShoppingError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})


def household_router(
    store: Store, foods: Mapping[str, Food], user_dependency: Callable, now: Callable[[], datetime] | None = None
) -> APIRouter:
    router = APIRouter(prefix="/household", tags=["household"])
    User = Annotated[UserContext, Depends(user_dependency)]
    clock = now or (lambda: datetime.now(UTC))
    joins = _JoinLimiter(JOIN_ATTEMPTS_PER_MINUTE)
    index = FoodIndex(foods)  # only to place free text in its supermarket section

    @router.get("")
    async def get_household(user: User) -> dict:
        return household_json(await store.get_household(user), user.uid)

    @router.post("")
    async def setup_household(user: User, body: HouseholdRequest) -> dict:
        """Create my household, or rename it and change my display name."""
        return household_json(await store.setup_household(user, body.name, body.display_name, clock()), user.uid)

    @router.post("/invites")
    async def create_invite(user: User) -> dict:
        """A new code for my partner (owner only). Shown once: only its hash is stored."""
        code = new_code()
        invite = await store.create_invite(user, code_hash(code), clock())
        return {"code": f"{code[:4]}-{code[4:]}", "expires_at": invite.expires_at}

    @router.post("/join")
    async def join(user: User, body: JoinRequest) -> dict:
        joins.check(user.uid)
        if not body.confirm:
            target = await store.preview_invite(user, code_hash(body.code), clock())
            return {"name": target.name, "members": [m.display_name for m in target.members.values()]}
        if not body.display_name.strip():
            raise HTTPException(status_code=422, detail="elige el nombre con el que te verá la otra persona")
        joined = await store.join_household(user, code_hash(body.code), body.display_name, clock())
        return household_json(joined, user.uid)

    @router.post("/leave")
    async def leave(user: User) -> dict:
        await store.leave_household(user)
        return {"household": None}

    @router.delete("/members/{member_uid}")
    async def remove_member(user: User, member_uid: str) -> dict:
        return household_json(await store.remove_member(user, member_uid), user.uid)

    @router.get("/shopping")
    async def get_list(user: User) -> ShoppingListView:
        return await shopping.view(user, store)

    @router.post("/shopping/items")
    async def add_items(user: User, body: ItemsRequest) -> list[ShoppingLine]:
        return await shopping.add_to_list(user, store, foods, body.items, clock(), ItemSource.APP, index)

    @router.patch("/shopping/items/{item_id}")
    async def check_item(user: User, item_id: str, body: CheckRequest) -> ShoppingLine:
        return await shopping.check(user, store, item_id, clock(), checked=body.checked)

    @router.delete("/shopping/items/{item_id}")
    async def remove_item(user: User, item_id: str) -> dict:
        await shopping.remove(user, store, item_id)
        return {"removed": item_id}

    @router.post("/shopping/clear-checked")
    async def clear_checked(user: User) -> dict:
        return {"removed": await store.clear_checked(user)}

    return router
