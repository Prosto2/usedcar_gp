"""Команды: намерения пользователя, которые обрабатывает сервисный слой."""
from dataclasses import dataclass, field


class Command:
    pass


@dataclass
class RegisterUser(Command):
    user_id: str
    username: str
    password: str


@dataclass
class UpdatePreferences(Command):
    user_id: str
    goals: list[dict]  # [{"param", "target", "kind", "hard"}]
    filters: dict = field(default_factory=dict)


@dataclass
class RunSelection(Command):
    selection_id: str
    user_id: str
    top_n: int = 10


@dataclass
class AddCar(Command):
    car_id: str
    fields: dict


@dataclass
class UpdateCar(Command):
    car_id: str
    fields: dict


@dataclass
class DeleteCar(Command):
    car_id: str
