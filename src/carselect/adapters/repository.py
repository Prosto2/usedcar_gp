"""Репозитории: коллекции агрегатов без знания о хранилище у вызывающего кода."""
from __future__ import annotations

import abc

from carselect.domain import model


class AbstractRepository(abc.ABC):
    def __init__(self):
        self.seen: set = set()  # агрегаты, у которых надо собрать события

    def add(self, obj) -> None:
        self._add(obj)
        self.seen.add(obj)

    def get(self, id: str):
        obj = self._get(id)
        if obj is not None:
            self.seen.add(obj)
        return obj

    def delete(self, obj) -> None:
        self._delete(obj)
        self.seen.add(obj)

    @abc.abstractmethod
    def _add(self, obj): ...

    @abc.abstractmethod
    def _get(self, id): ...

    @abc.abstractmethod
    def _delete(self, obj): ...

    @abc.abstractmethod
    def list(self) -> list: ...


class SqlAlchemyRepository(AbstractRepository):
    model_class: type

    def __init__(self, session):
        super().__init__()
        self.session = session

    def _add(self, obj):
        self.session.add(obj)

    def _get(self, id):
        return self.session.get(self.model_class, id)

    def _delete(self, obj):
        self.session.delete(obj)

    def list(self):
        return self.session.query(self.model_class).all()


class CarRepository(SqlAlchemyRepository):
    model_class = model.Car


class SelectionRepository(SqlAlchemyRepository):
    model_class = model.Selection

    def list_for_user(self, user_id: str) -> list[model.Selection]:
        return (
            self.session.query(model.Selection)
            .filter_by(user_id=user_id)
            .order_by(model.Selection.created_at.desc())
            .all()
        )


class UserRepository(SqlAlchemyRepository):
    model_class = model.User

    def get_by_username(self, username: str) -> model.User | None:
        user = self.session.query(model.User).filter_by(username=username).first()
        if user is not None:
            self.seen.add(user)
        return user
