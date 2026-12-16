from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable

from carselect.domain import commands, events, model
from carselect.domain.goal_programming import GPSolver
from carselect.domain.selection import rank_cars
from carselect.service_layer.unit_of_work import AbstractUnitOfWork

logger = logging.getLogger("carselect")

def register_user(cmd: commands.RegisterUser, uow: AbstractUnitOfWork):
    with uow:
        if uow.users.get_by_username(cmd.username.strip()):
            raise model.DomainError("Пользователь с таким именем уже существует")
        uow.users.add(model.User.register(cmd.user_id, cmd.username, cmd.password))
        uow.commit()


def update_preferences(cmd: commands.UpdatePreferences, uow: AbstractUnitOfWork):
    goals = [model.Goal.from_dict(g) for g in cmd.goals]
    filters = model.Filters.from_dict(cmd.filters)
    with uow:
        user = uow.users.get(cmd.user_id)
        if user is None:
            raise model.DomainError("Пользователь не найден")
        user.set_preferences(goals, filters)
        uow.commit()


def run_selection(cmd: commands.RunSelection, uow: AbstractUnitOfWork,
                  solver: GPSolver, clock: Callable[[], datetime]):
    now = clock()
    with uow:
        user = uow.users.get(cmd.user_id)
        if user is None:
            raise model.DomainError("Пользователь не найден")
        cars = uow.cars.list()
        try:
            ranking = rank_cars(cars, user.goals, user.filters, solver,
                                current_year=now.year, top_n=cmd.top_n)
        except model.DomainError as exc:
            user.events.append(events.SelectionFailed(user_id=user.id, reason=str(exc)))
            raise
        selection = model.Selection(cmd.selection_id, user.id, now, user.goals, user.filters, ranking)
        selection.events.append(events.SelectionCompleted(
            selection_id=selection.id, user_id=user.id,
            top_car_ids=[r.car_id for r in ranking[:3]],
        ))
        uow.selections.add(selection)
        uow.commit()


def add_car(cmd: commands.AddCar, uow: AbstractUnitOfWork):
    with uow:
        car = model.Car(id=cmd.car_id, **cmd.fields)
        car.events.append(events.CarAdded(car_id=car.id))
        uow.cars.add(car)
        uow.commit()


def update_car(cmd: commands.UpdateCar, uow: AbstractUnitOfWork):
    with uow:
        car = uow.cars.get(cmd.car_id)
        if car is None:
            raise model.DomainError("Автомобиль не найден")
        car.update(**cmd.fields)
        uow.commit()


def delete_car(cmd: commands.DeleteCar, uow: AbstractUnitOfWork):
    with uow:
        car = uow.cars.get(cmd.car_id)
        if car is None:
            raise model.DomainError("Автомобиль не найден")
        car.events.append(events.CarDeleted(car_id=car.id))
        uow.cars.delete(car)
        uow.commit()


# ----------------------------- события -------------------------------------
def count_recommendations(event: events.SelectionCompleted, uow: AbstractUnitOfWork):
    """Тройка лидеров подбора получает +1 к счётчику «рекомендован»."""
    with uow:
        for car_id in event.top_car_ids:
            car = uow.cars.get(car_id)
            if car is not None:
                car.mark_recommended()
        uow.commit()


def log_event(event: events.Event):
    logger.info("Событие: %s", event)


EVENT_HANDLERS: dict[type[events.Event], list[Callable]] = {
    events.UserRegistered: [log_event],
    events.PreferencesUpdated: [log_event],
    events.SelectionCompleted: [count_recommendations, log_event],
    events.SelectionFailed: [log_event],
    events.CarAdded: [log_event],
    events.CarUpdated: [log_event],
    events.CarDeleted: [log_event],
}

COMMAND_HANDLERS: dict[type[commands.Command], Callable] = {
    commands.RegisterUser: register_user,
    commands.UpdatePreferences: update_preferences,
    commands.RunSelection: run_selection,
    commands.AddCar: add_car,
    commands.UpdateCar: update_car,
    commands.DeleteCar: delete_car,
}
