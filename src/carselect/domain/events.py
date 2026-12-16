"""Доменные события: что уже произошло в системе."""
from dataclasses import dataclass


class Event:
    pass


@dataclass
class UserRegistered(Event):
    user_id: str
    username: str


@dataclass
class PreferencesUpdated(Event):
    user_id: str


@dataclass
class SelectionCompleted(Event):
    selection_id: str
    user_id: str
    top_car_ids: list[str]


@dataclass
class SelectionFailed(Event):
    user_id: str
    reason: str


@dataclass
class CarAdded(Event):
    car_id: str


@dataclass
class CarUpdated(Event):
    car_id: str


@dataclass
class CarDeleted(Event):
    car_id: str
