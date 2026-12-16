"""Сторона чтения (CQRS): запросы для страниц, без изменения состояния."""
from __future__ import annotations

from carselect.domain import model
from carselect.service_layer.unit_of_work import AbstractUnitOfWork

SORT_KEYS = {"price", "mileage", "year", "consumption", "power", "trunk", "insurance", "recommended_count"}


def catalog(uow: AbstractUnitOfWork, brand: str = "", body: str = "", transmission: str = "",
            fuel: str = "", price_max: int | None = None, sort: str = "price",
            order: str = "asc") -> list[model.Car]:
    with uow:
        cars = uow.cars.list()
    if brand:
        cars = [c for c in cars if c.brand.lower() == brand.lower()]
    if body:
        cars = [c for c in cars if c.body == body]
    if transmission:
        cars = [c for c in cars if c.transmission == transmission]
    if fuel:
        cars = [c for c in cars if c.fuel == fuel]
    if price_max:
        cars = [c for c in cars if c.price <= price_max]
    key = sort if sort in SORT_KEYS else "price"
    return sorted(cars, key=lambda c: getattr(c, key) or 0, reverse=(order == "desc"))


def brands(uow: AbstractUnitOfWork) -> list[str]:
    with uow:
        return sorted({c.brand for c in uow.cars.list()})


def car(uow: AbstractUnitOfWork, car_id: str) -> model.Car | None:
    with uow:
        return uow.cars.get(car_id)


def cars_by_ids(uow: AbstractUnitOfWork, ids: list[str]) -> list[model.Car]:
    with uow:
        found = [uow.cars.get(i) for i in ids]
    return [c for c in found if c is not None]


def user(uow: AbstractUnitOfWork, user_id: str) -> model.User | None:
    with uow:
        return uow.users.get(user_id)


def user_by_name(uow: AbstractUnitOfWork, username: str) -> model.User | None:
    with uow:
        return uow.users.get_by_username(username)


def selection(uow: AbstractUnitOfWork, selection_id: str) -> model.Selection | None:
    with uow:
        return uow.selections.get(selection_id)


def history(uow: AbstractUnitOfWork, user_id: str) -> list[model.Selection]:
    with uow:
        return uow.selections.list_for_user(user_id)
