"""Отображение доменных классов на таблицы (imperative mapping, как у Персиваля).

Доменная модель ничего не знает о SQLAlchemy: связь задаётся здесь.
"""
from __future__ import annotations

from sqlalchemy import JSON, Column, DateTime, Float, Integer, MetaData, String, Table, Text, event
from sqlalchemy.orm import registry
from sqlalchemy.types import TypeDecorator

from carselect.domain import model

metadata = MetaData()
mapper_registry = registry(metadata=metadata)


class GoalList(TypeDecorator):
    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return [g.to_dict() for g in value] if value is not None else None

    def process_result_value(self, value, dialect):
        return [model.Goal.from_dict(d) for d in value] if value is not None else []


class FiltersType(TypeDecorator):
    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.to_dict() if value is not None else None

    def process_result_value(self, value, dialect):
        return model.Filters.from_dict(value)


class RankingType(TypeDecorator):
    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return [r.to_dict() for r in value] if value is not None else None

    def process_result_value(self, value, dialect):
        return [model.RankedCar.from_dict(d) for d in value] if value is not None else []


cars = Table(
    "cars", metadata,
    Column("id", String(32), primary_key=True),
    Column("brand", String(64), nullable=False),
    Column("model", String(64), nullable=False),
    Column("year", Integer, nullable=False),
    Column("price", Integer, nullable=False),
    Column("mileage", Integer, nullable=False),
    Column("consumption", Float, nullable=False),
    Column("power", Integer, nullable=False),
    Column("trunk", Integer, nullable=False),
    Column("insurance", Integer, nullable=False),
    Column("body", String(32), nullable=False),
    Column("transmission", String(32), nullable=False),
    Column("fuel", String(32), nullable=False),
    Column("city", String(64)),
    Column("description", Text),
    Column("recommended_count", Integer, default=0),
)

users = Table(
    "users", metadata,
    Column("id", String(32), primary_key=True),
    Column("username", String(64), unique=True, nullable=False),
    Column("password_hash", String(256), nullable=False),
    Column("goals", GoalList),
    Column("filters", FiltersType),
)

selections = Table(
    "selections", metadata,
    Column("id", String(32), primary_key=True),
    Column("user_id", String(32), nullable=False, index=True),
    Column("created_at", DateTime, nullable=False),
    Column("goals", GoalList),
    Column("filters", FiltersType),
    Column("results", RankingType),
)

_started = False


def start_mappers() -> None:
    global _started
    if _started:
        return
    mapper_registry.map_imperatively(model.Car, cars)
    mapper_registry.map_imperatively(model.User, users)
    mapper_registry.map_imperatively(model.Selection, selections)
    _started = True


# У объектов, загруженных из БД, __init__ не вызывается — заводим список событий
@event.listens_for(model.Car, "load", propagate=True)
@event.listens_for(model.User, "load", propagate=True)
@event.listens_for(model.Selection, "load", propagate=True)
def _receive_load(obj, _):
    obj.events = []
