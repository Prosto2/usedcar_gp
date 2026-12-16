"""Сборка приложения: внедрение зависимостей в обработчики (как у Персиваля, гл. 13)."""
from __future__ import annotations

import inspect
import logging
from datetime import datetime
from typing import Callable

from carselect import config
from carselect.adapters import orm
from carselect.adapters.pyomo_solver import PyomoGPSolver
from carselect.domain.goal_programming import GPSolver
from carselect.service_layer import handlers
from carselect.service_layer.messagebus import MessageBus
from carselect.service_layer.unit_of_work import AbstractUnitOfWork, SqlAlchemyUnitOfWork, default_session_factory


def bootstrap(
    start_orm: bool = True,
    uow: AbstractUnitOfWork | None = None,
    solver: GPSolver | None = None,
    clock: Callable[[], datetime] = datetime.now,
    db_url: str | None = None,
    seed: bool = True,
) -> MessageBus:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("pyomo").setLevel(logging.WARNING)
    if start_orm:
        orm.start_mappers()
    if uow is None:
        session_factory, engine = default_session_factory(db_url)
        orm.metadata.create_all(engine)
        uow = SqlAlchemyUnitOfWork(session_factory)
    solver = solver or PyomoGPSolver(config.get_solver_name())

    dependencies = {"uow": uow, "solver": solver, "clock": clock}
    bus = MessageBus(
        uow=uow,
        event_handlers={
            event_type: [inject(h, dependencies) for h in hs]
            for event_type, hs in handlers.EVENT_HANDLERS.items()
        },
        command_handlers={
            command_type: inject(h, dependencies)
            for command_type, h in handlers.COMMAND_HANDLERS.items()
        },
    )
    if seed:
        from carselect.seed import seed_cars
        seed_cars(bus)
    return bus


def inject(handler: Callable, dependencies: dict) -> Callable:
    params = inspect.signature(handler).parameters
    deps = {name: dep for name, dep in dependencies.items() if name in params}
    return lambda message: handler(message, **deps)
