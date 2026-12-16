"""Unit of Work: одна атомарная операция над хранилищем."""
from __future__ import annotations

import abc

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from carselect import config
from carselect.adapters import repository


class AbstractUnitOfWork(abc.ABC):
    cars: repository.AbstractRepository
    users: repository.AbstractRepository
    selections: repository.AbstractRepository

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.rollback()

    def commit(self):
        self._commit()

    def collect_new_events(self):
        for repo in (self.cars, self.users, self.selections):
            for obj in repo.seen:
                while getattr(obj, "events", None):
                    yield obj.events.pop(0)

    @abc.abstractmethod
    def _commit(self): ...

    @abc.abstractmethod
    def rollback(self): ...


def default_session_factory(db_url: str | None = None):
    url = db_url or config.get_db_url()
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    engine = create_engine(url, **kwargs)
    return sessionmaker(bind=engine, expire_on_commit=False), engine


class SqlAlchemyUnitOfWork(AbstractUnitOfWork):
    def __init__(self, session_factory):
        self.session_factory = session_factory

    def __enter__(self):
        self.session = self.session_factory()
        self.cars = repository.CarRepository(self.session)
        self.users = repository.UserRepository(self.session)
        self.selections = repository.SelectionRepository(self.session)
        return super().__enter__()

    def __exit__(self, *args):
        # отсоединяем объекты, чтобы rollback не «протух» их атрибуты для чтения
        self.session.expunge_all()
        super().__exit__(*args)
        self.session.close()

    def _commit(self):
        self.session.commit()

    def rollback(self):
        self.session.rollback()
