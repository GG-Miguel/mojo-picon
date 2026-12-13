import httpx
import pytest
from tests.fakes import FakeProvider, consented

from mojo_picon.agents import build_graph
from mojo_picon.api.app import AppDeps, create_app
from mojo_picon.auth import InvalidTokenError, UserContext
from mojo_picon.observability import NullTracer
from mojo_picon.store import InMemoryStore
from mojo_picon.tools.energy import load_met_table
from mojo_picon.tools.foods import load_foods

FOODS = load_foods()
TOKENS = {"tok-miguel": "miguel", "tok-noelia": "noelia", "tok-intrusa": "intrusa", "tok-nueva": "nueva"}


class FakeVerifier:
    async def delete_account(self, uid: str) -> None:
        pass

    async def verify(self, token: str) -> UserContext:
        if token not in TOKENS:
            raise InvalidTokenError("bad token")
        return UserContext(uid=TOKENS[token])


@pytest.fixture
async def api():
    store = InMemoryStore()
    await consented(store, "miguel", "noelia", "intrusa")  # «nueva» has not accepted the terms
    deps = AppDeps(
        verifier=FakeVerifier(),
        store=store,
        foods=FOODS,
        activities=load_met_table(),
        graph=build_graph(FakeProvider(), FOODS),
        tracer=NullTracer(),
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(deps)), base_url="http://t") as c:
        yield c


def auth(uid: str) -> dict:
    return {"Authorization": f"Bearer tok-{uid}"}


async def make_couple(api) -> str:
    r = await api.post("/household", json={"name": "Casa", "display_name": "Miguel"}, headers=auth("miguel"))
    assert r.status_code == 200
    code = (await api.post("/household/invites", headers=auth("miguel"))).json()["code"]
    preview = await api.post("/household/join", json={"code": code}, headers=auth("noelia"))
    assert preview.json() == {"name": "Casa", "members": ["Miguel"]}
    joined = await api.post(
        "/household/join",
        json={"code": code.lower(), "display_name": "Noelia", "confirm": True},
        headers=auth("noelia"),
    )
    assert joined.status_code == 200, joined.text
    return code


async def test_a_couple_sets_up_the_household_and_shares_the_list(api):
    await make_couple(api)
    household = (await api.get("/household", headers=auth("noelia"))).json()["household"]
    assert [m["display_name"] for m in household["members"]] == ["Miguel", "Noelia"]
    assert household["my_role"] == "member" and household["full"]

    items = {"items": [{"food_id": "leche_semidesnatada", "quantity": 2, "unit": "l"}, {"text": "jabón"}]}
    assert (await api.post("/household/shopping/items", json=items, headers=auth("miguel"))).status_code == 200
    r = await api.patch("/household/shopping/items/txt_jabon", json={"checked": True}, headers=auth("noelia"))
    assert r.json()["checked_by"] == "Noelia"

    view = (await api.get("/household/shopping", headers=auth("miguel"))).json()
    assert view["pending"] == 1 and view["sections"]["lacteos"][0]["amount"] == "2 l"
    assert (await api.post("/household/shopping/clear-checked", headers=auth("miguel"))).json() == {"removed": 1}


async def test_a_code_works_once(api):
    code = await make_couple(api)
    await api.post("/household/leave", headers=auth("noelia"))
    r = await api.post("/household/join", json={"code": code}, headers=auth("intrusa"))
    assert r.status_code == 409 and "no es válido" in r.json()["detail"]


async def test_join_attempts_are_limited(api):
    for _ in range(5):
        assert (
            await api.post("/household/join", json={"code": "XXXX-XXXX"}, headers=auth("intrusa"))
        ).status_code == 409
    assert (await api.post("/household/join", json={"code": "XXXX-XXXX"}, headers=auth("intrusa"))).status_code == 429


async def test_strangers_and_removed_members_are_refused(api):
    await make_couple(api)
    await api.post("/household/shopping/items", json={"items": [{"text": "pan"}]}, headers=auth("miguel"))
    assert (await api.get("/household/shopping", headers=auth("intrusa"))).json()["sections"] == {}
    r = await api.delete("/household/shopping/items/txt_pan", headers=auth("intrusa"))
    assert r.status_code == 403

    assert (await api.delete("/household/members/noelia", headers=auth("noelia"))).status_code == 409
    assert (await api.delete("/household/members/noelia", headers=auth("miguel"))).status_code == 200
    assert (await api.patch("/household/shopping/items/txt_pan", json={}, headers=auth("noelia"))).status_code == 403


async def test_the_household_needs_the_terms_and_a_token(api):
    assert (await api.get("/household", headers=auth("nueva"))).status_code == 403
    assert (await api.get("/household")).status_code == 401


async def test_joining_needs_a_display_name(api):
    await api.post("/household", json={"name": "Casa", "display_name": "Miguel"}, headers=auth("miguel"))
    code = (await api.post("/household/invites", headers=auth("miguel"))).json()["code"]
    r = await api.post("/household/join", json={"code": code, "confirm": True}, headers=auth("noelia"))
    assert r.status_code == 422
