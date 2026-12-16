"""Сервисный слой с поддельным хранилищем (FakeUnitOfWork), без БД."""
from datetime import datetime

import pytest

from carselect import bootstrap
from carselect.adapters import repository
from carselect.adapters.pyomo_solver import PyomoGPSolver
from carselect.domain import commands, events, model
from carselect.service_layer import unit_of_work


class FakeRepository(repository.AbstractRepository):
    def __init__(self):
        super().__init__()
        self._items = {}

    def _add(self, obj):
        self._items[obj.id] = obj

    def _get(self, id):
        return self._items.get(id)

    def _delete(self, obj):
        self._items.pop(obj.id, None)

    def list(self):
        return list(self._items.values())

    def get_by_username(self, username):
        return next((u for u in self._items.values() if u.username == username), None)

    def list_for_user(self, user_id):
        return [s for s in self._items.values() if s.user_id == user_id]


class FakeUnitOfWork(unit_of_work.AbstractUnitOfWork):
    def __init__(self):
        self.cars, self.users, self.selections = FakeRepository(), FakeRepository(), FakeRepository()
        self.committed = False

    def _commit(self):
        self.committed = True

    def rollback(self):
        pass


@pytest.fixture
def bus():
    return bootstrap.bootstrap(start_orm=False, uow=FakeUnitOfWork(), solver=PyomoGPSolver(),
                               clock=lambda: datetime(2026, 12, 13), seed=True)


def test_seed_adds_cars(bus):
    assert len(bus.uow.cars.list()) == 32


def test_register_and_duplicate(bus):
    bus.handle(commands.RegisterUser("u1", "ivan", "1234"))
    assert bus.uow.users.get("u1").check_password("1234")
    with pytest.raises(model.DomainError):
        bus.handle(commands.RegisterUser("u2", "ivan", "5678"))


def test_selection_saves_ranking_and_counts_recommendations(bus):
    bus.handle(commands.RegisterUser("u1", "ivan", "1234"))
    bus.handle(commands.RunSelection("s1", "u1", top_n=5))
    sel = bus.uow.selections.get("s1")
    assert len(sel.results) == 5
    top3 = [r.car_id for r in sel.results[:3]]
    assert all(bus.uow.cars.get(cid).recommended_count == 1 for cid in top3)


def test_update_preferences_changes_result(bus):
    bus.handle(commands.RegisterUser("u1", "ivan", "1234"))
    bus.handle(commands.UpdatePreferences("u1", goals=[
        {"param": "trunk", "target": 700, "kind": "at_least", "hard": False},
    ]))
    bus.handle(commands.RunSelection("s1", "u1", top_n=1))
    assert bus.uow.selections.get("s1").results[0].car_title.startswith("Skoda Kodiaq")


def test_failed_selection_emits_event(bus, caplog):
    bus.handle(commands.RegisterUser("u1", "ivan", "1234"))
    bus.handle(commands.UpdatePreferences("u1", goals=[
        {"param": "price", "target": 1000, "kind": "at_most", "hard": True},
        {"param": "power", "target": 100, "kind": "at_least", "hard": False},
    ]))
    with caplog.at_level("INFO", logger="carselect"), pytest.raises(model.DomainError):
        bus.handle(commands.RunSelection("s1", "u1"))
    assert "SelectionFailed" in caplog.text
