"""Доменная модель: автомобиль, цели пользователя, пользователь, подбор."""
from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from carselect.domain import events


class DomainError(Exception):
    """Нарушение бизнес-правила; текст показывается пользователю."""


# ---------------------------------------------------------------------------
# Параметры автомобиля, по которым ставятся цели
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Parameter:
    key: str
    label: str
    unit: str


PARAMETERS: dict[str, Parameter] = {
    p.key: p
    for p in [
        Parameter("price", "Цена", "₽"),
        Parameter("mileage", "Пробег", "км"),
        Parameter("age", "Возраст", "лет"),
        Parameter("consumption", "Расход топлива", "л/100 км"),
        Parameter("power", "Мощность", "л.с."),
        Parameter("trunk", "Объём багажника", "л"),
        Parameter("insurance", "Страховка в год", "₽"),
    ]
}

BODY_TYPES = ["седан", "хэтчбек", "лифтбек", "универсал", "кроссовер", "минивэн"]
TRANSMISSIONS = ["механика", "автомат", "вариатор", "робот"]
FUELS = ["бензин", "дизель", "гибрид"]


class Car:
    """Агрегат «Автомобиль» из каталога."""

    def __init__(
        self,
        id: str,
        brand: str,
        model: str,
        year: int,
        price: int,
        mileage: int,
        consumption: float,
        power: int,
        trunk: int,
        insurance: int,
        body: str,
        transmission: str,
        fuel: str,
        city: str = "",
        description: str = "",
        recommended_count: int = 0,
    ):
        self.id = id
        self.brand = brand
        self.model = model
        self.year = year
        self.price = price
        self.mileage = mileage
        self.consumption = consumption
        self.power = power
        self.trunk = trunk
        self.insurance = insurance
        self.body = body
        self.transmission = transmission
        self.fuel = fuel
        self.city = city
        self.description = description
        self.recommended_count = recommended_count
        self.events: list[events.Event] = []
        self.validate()

    @property
    def title(self) -> str:
        return f"{self.brand} {self.model} ({self.year})"

    def age(self, current_year: int) -> int:
        return max(current_year - self.year, 0)

    def param(self, key: str, current_year: int) -> float:
        if key == "age":
            return float(self.age(current_year))
        return float(getattr(self, key))

    def validate(self) -> None:
        if not self.brand or not self.model:
            raise DomainError("Укажите марку и модель")
        if not 1980 <= int(self.year) <= datetime.now().year + 1:
            raise DomainError("Некорректный год выпуска")
        for key in ("price", "mileage", "consumption", "power", "trunk", "insurance"):
            if getattr(self, key) is None or getattr(self, key) < 0:
                raise DomainError(f"Параметр «{key}» должен быть неотрицательным")
        if self.body not in BODY_TYPES:
            raise DomainError("Неизвестный тип кузова")
        if self.transmission not in TRANSMISSIONS:
            raise DomainError("Неизвестный тип КПП")
        if self.fuel not in FUELS:
            raise DomainError("Неизвестный тип топлива")

    def update(self, **fields) -> None:
        for key, value in fields.items():
            setattr(self, key, value)
        self.validate()
        self.events.append(events.CarUpdated(car_id=self.id))

    def mark_recommended(self) -> None:
        self.recommended_count = (self.recommended_count or 0) + 1


# ---------------------------------------------------------------------------
# Цели и фильтры пользователя (объекты-значения)
# ---------------------------------------------------------------------------
class GoalKind(str, Enum):
    AT_MOST = "at_most"  # «не больше» → штрафуем p
    AT_LEAST = "at_least"  # «не меньше» → штрафуем n
    EXACT = "exact"  # «около» → штрафуем n и p

    @property
    def label(self) -> str:
        return {"at_most": "не больше", "at_least": "не меньше", "exact": "около"}[self.value]


@dataclass(frozen=True)
class Goal:
    param: str
    target: float
    kind: GoalKind
    hard: bool = False  # True → жёсткое ограничение, а не цель

    def __post_init__(self):
        if self.param not in PARAMETERS:
            raise DomainError(f"Неизвестный параметр: {self.param}")
        if self.target is None or self.target <= 0:
            label = PARAMETERS[self.param].label
            raise DomainError(f"Целевое значение «{label}» должно быть больше нуля")
        if self.hard and self.kind == GoalKind.EXACT:
            label = PARAMETERS[self.param].label
            raise DomainError(
                f"«{label}»: жёстким может быть только ограничение «не больше» или «не меньше»"
            )

    @property
    def penalize_under(self) -> bool:
        return self.kind in (GoalKind.AT_LEAST, GoalKind.EXACT)

    @property
    def penalize_over(self) -> bool:
        return self.kind in (GoalKind.AT_MOST, GoalKind.EXACT)

    def to_dict(self) -> dict:
        return {"param": self.param, "target": self.target, "kind": self.kind.value, "hard": self.hard}

    @classmethod
    def from_dict(cls, d: dict) -> "Goal":
        return cls(param=d["param"], target=float(d["target"]), kind=GoalKind(d["kind"]), hard=bool(d.get("hard")))


@dataclass(frozen=True)
class Filters:
    """Категориальные пожелания: пустой список = подходит любое значение."""

    bodies: tuple[str, ...] = ()
    transmissions: tuple[str, ...] = ()
    fuels: tuple[str, ...] = ()

    def accepts(self, car: Car) -> bool:
        return (
            (not self.bodies or car.body in self.bodies)
            and (not self.transmissions or car.transmission in self.transmissions)
            and (not self.fuels or car.fuel in self.fuels)
        )

    def to_dict(self) -> dict:
        return {"bodies": list(self.bodies), "transmissions": list(self.transmissions), "fuels": list(self.fuels)}

    @classmethod
    def from_dict(cls, d: dict | None) -> "Filters":
        d = d or {}
        return cls(tuple(d.get("bodies", ())), tuple(d.get("transmissions", ())), tuple(d.get("fuels", ())))


DEFAULT_GOALS = [
    Goal("price", 1_800_000, GoalKind.AT_MOST),
    Goal("mileage", 80_000, GoalKind.AT_MOST),
    Goal("age", 6, GoalKind.AT_MOST),
    Goal("consumption", 7.0, GoalKind.AT_MOST),
    Goal("power", 130, GoalKind.AT_LEAST),
    Goal("trunk", 450, GoalKind.AT_LEAST),
    Goal("insurance", 55_000, GoalKind.AT_MOST),
]


# ---------------------------------------------------------------------------
# Пользователь
# ---------------------------------------------------------------------------
def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return salt.hex() + "$" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    salt_hex, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_password(password, bytes.fromhex(salt_hex)), stored)


class User:
    """Агрегат «Пользователь» с профилем предпочтений."""

    def __init__(self, id: str, username: str, password_hash: str,
                 goals: list[Goal] | None = None, filters: Filters | None = None):
        self.id = id
        self.username = username
        self.password_hash = password_hash
        self.goals = list(goals) if goals is not None else list(DEFAULT_GOALS)
        self.filters = filters or Filters()
        self.events: list[events.Event] = []

    @classmethod
    def register(cls, id: str, username: str, password: str) -> "User":
        username = (username or "").strip()
        if len(username) < 3:
            raise DomainError("Имя пользователя — минимум 3 символа")
        if len(password or "") < 4:
            raise DomainError("Пароль — минимум 4 символа")
        user = cls(id=id, username=username, password_hash=hash_password(password))
        user.events.append(events.UserRegistered(user_id=id, username=username))
        return user

    def check_password(self, password: str) -> bool:
        return verify_password(password, self.password_hash)

    def set_preferences(self, goals: list[Goal], filters: Filters) -> None:
        if not goals:
            raise DomainError("Включите хотя бы одну цель")
        if len({g.param for g in goals}) != len(goals):
            raise DomainError("Каждый параметр может встречаться только один раз")
        if not any(not g.hard for g in goals):
            raise DomainError("Нужна хотя бы одна мягкая цель (не жёсткое ограничение)")
        self.goals = list(goals)
        self.filters = filters
        self.events.append(events.PreferencesUpdated(user_id=self.id))


# ---------------------------------------------------------------------------
# Результат подбора
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class GoalOutcome:
    param: str
    achieved: float
    target: float
    kind: str
    under: float
    over: float
    penalty_pct: float  # вклад цели в целевую функцию, %
    hard: bool = False

    @property
    def satisfied(self) -> bool:
        return self.penalty_pct < 1e-9


@dataclass(frozen=True)
class RankedCar:
    rank: int
    car_id: str
    car_title: str
    score_pct: float  # значение целевой функции z, %
    outcomes: tuple[GoalOutcome, ...]

    def to_dict(self) -> dict:
        return {
            "rank": self.rank, "car_id": self.car_id, "car_title": self.car_title,
            "score_pct": self.score_pct, "outcomes": [o.__dict__ for o in self.outcomes],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "RankedCar":
        return cls(d["rank"], d["car_id"], d["car_title"], d["score_pct"],
                   tuple(GoalOutcome(**o) for o in d["outcomes"]))


class Selection:
    """Агрегат «Подбор»: снимок целей пользователя и полученный рейтинг."""

    def __init__(self, id: str, user_id: str, created_at: datetime, goals: list[Goal],
                 filters: Filters, results: list[RankedCar]):
        self.id = id
        self.user_id = user_id
        self.created_at = created_at
        self.goals = list(goals)
        self.filters = filters
        self.results = list(results)
        self.events: list[events.Event] = []
