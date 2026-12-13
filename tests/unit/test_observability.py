"""Right to erasure in Langfuse (DELETE /me): finding and deleting all of a user's traces."""

import inspect
from types import SimpleNamespace

import pytest

from mojo_picon.observability import forget_traces


class FakeLangfuseApi:
    """Root observations of a user in pages, as `observations.get_many` returns them in Langfuse 5."""

    def __init__(self, pages: list[list[str]]):
        self._pages = pages
        self.queries: list[dict] = []
        self.deleted: list[list[str]] = []
        self.observations = SimpleNamespace(get_many=self._get_many)
        self.trace = SimpleNamespace(delete_multiple=self._delete_multiple)

    async def _get_many(self, **query):
        self.queries.append(query)
        index = int(query["cursor"] or 0)
        cursor = str(index + 1) if index + 1 < len(self._pages) else None
        data = [SimpleNamespace(trace_id=t) for t in self._pages[index]]
        return SimpleNamespace(data=data, meta=SimpleNamespace(cursor=cursor))

    async def _delete_multiple(self, *, trace_ids):
        self.deleted.append(list(trace_ids))


async def test_all_pages_are_read_before_deleting_in_batches():
    api = FakeLangfuseApi([[f"t{n}" for n in range(150)], ["t149", "t150"], []])
    assert await forget_traces(api, "uid-1", batch=100) == 151  # t149 counted once
    assert [q["cursor"] for q in api.queries] == [None, "1", "2"]
    assert all(q["user_id"] == "uid-1" and q["is_root_observation"] for q in api.queries)
    assert [len(b) for b in api.deleted] == [100, 51]


async def test_a_user_without_traces_deletes_nothing():
    api = FakeLangfuseApi([[]])
    assert await forget_traces(api, "uid-1") == 0 and api.deleted == []


async def test_the_listing_is_bounded(monkeypatch):
    monkeypatch.setattr("mojo_picon.observability.MAX_TRACE_PAGES", 2)
    api = FakeLangfuseApi([["a"], ["b"], ["c"]])
    with pytest.raises(RuntimeError):
        await forget_traces(api, "uid-1")
    assert api.deleted == []  # nothing half-done


def test_the_installed_langfuse_still_has_what_forget_traces_calls(monkeypatch):
    """Contract with the real client: langfuse 5 removed `trace.list` and DELETE /me broke silently,
    because the other tests use a fake tracer (found on 2026-12-12, after a grouped Dependabot update)."""
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setenv("LANGFUSE_HOST", "http://localhost:9")
    from langfuse import Langfuse

    api = Langfuse(environment="test", tracing_enabled=False).async_api
    query = inspect.signature(api.observations.get_many).parameters
    assert {"user_id", "is_root_observation", "fields", "limit", "cursor"} <= set(query)
    assert "trace_ids" in inspect.signature(api.trace.delete_multiple).parameters
