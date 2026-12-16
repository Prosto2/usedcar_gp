"""Шина сообщений: команда → один обработчик, событие → несколько обработчиков."""
from __future__ import annotations

import logging
from typing import Callable, Union

from carselect.domain import commands, events
from carselect.service_layer.unit_of_work import AbstractUnitOfWork

logger = logging.getLogger("carselect")
Message = Union[commands.Command, events.Event]


class MessageBus:
    def __init__(self, uow: AbstractUnitOfWork,
                 event_handlers: dict[type[events.Event], list[Callable]],
                 command_handlers: dict[type[commands.Command], Callable]):
        self.uow = uow
        self.event_handlers = event_handlers
        self.command_handlers = command_handlers

    def handle(self, message: Message) -> None:
        self.queue = [message]
        error: Exception | None = None
        while self.queue:
            message = self.queue.pop(0)
            if isinstance(message, events.Event):
                self._handle_event(message)
            elif isinstance(message, commands.Command):
                try:
                    self._handle_command(message)
                except Exception as exc:  # события (например, SelectionFailed) всё равно обработаем
                    error = exc
            else:
                raise TypeError(f"{message} не команда и не событие")
        if error is not None:
            raise error

    def _handle_command(self, command: commands.Command) -> None:
        handler = self.command_handlers[type(command)]
        try:
            handler(command)
        finally:
            # события публикуются и при ошибке (например, SelectionFailed)
            self.queue.extend(self.uow.collect_new_events())

    def _handle_event(self, event: events.Event) -> None:
        for handler in self.event_handlers.get(type(event), []):
            try:
                handler(event)
                self.queue.extend(self.uow.collect_new_events())
            except Exception:
                logger.exception("Ошибка обработки события %s", event)
