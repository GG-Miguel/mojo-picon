"""After startup the app runs its warm-up once, in the background, and a failing one does not stop it."""

import threading

from fastapi.testclient import TestClient
from tests.unit.test_household_api import FakeVerifier

from mojo_picon.api.app import AppDeps, create_app
from mojo_picon.llm import Role, warm_up
from mojo_picon.observability import NullTracer
from mojo_picon.store import InMemoryStore
from mojo_picon.tools.energy import load_met_table
from mojo_picon.tools.foods import load_foods


def deps(warm):
    return AppDeps(verifier=FakeVerifier(), store=InMemoryStore(), foods=load_foods(), activities=load_met_table(),
                   graph=None, tracer=NullTracer(), warm_up=warm)  # fmt: skip


def test_the_warm_up_runs_once_after_startup_without_blocking_it():
    done = threading.Event()
    calls = []

    def warm():
        calls.append(threading.current_thread().name)
        done.set()

    with TestClient(create_app(deps(warm))) as client:
        assert client.get("/health").status_code == 200
        assert done.wait(5)
    assert len(calls) == 1 and calls[0] != threading.main_thread().name


def test_a_failing_warm_up_is_logged_and_the_app_keeps_serving(caplog):
    def broken():
        raise RuntimeError("no gateway")

    with TestClient(create_app(deps(broken))) as client:
        assert client.get("/health").status_code == 200
    assert "warm-up failed" in caplog.text


def test_production_warms_the_guardian_and_the_coach_models_only():
    built = []

    class Models:
        def get(self, role):
            built.append(role)

    warm_up(Models())
    assert built == [Role.GUARDIAN, Role.COACH]
