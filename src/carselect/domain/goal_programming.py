"""Описание задачи классического целевого программирования (Classical Goal Programming).

Модуль не зависит от Pyomo: здесь только структура задачи и порт (абстрактный
решатель). Конкретный решатель (Pyomo + HiGHS) живёт в слое адаптеров.

Классическая постановка (Papathanasiou & Ploskas, 2018, разд. 6.2):

    min z = h(n, p)
    s.t. f_i(x) + n_i - p_i = b_i,   i = 1..m   (мягкие ограничения — цели)
         x ∈ F                                  (жёсткие ограничения)
         n_i, p_i >= 0

n_i — недовыполнение цели, p_i — перевыполнение. В целевую функцию входят только
нежелательные отклонения: для цели «не больше» — p_i, «не меньше» — n_i,
«ровно» — оба. Каждое отклонение делится на normalizer (у нас — на b_i), чтобы
сумма не складывала рубли с километрами.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping


class VarKind(str, Enum):
    BINARY = "binary"
    INTEGER = "integer"
    CONTINUOUS = "continuous"


class Sense(str, Enum):
    LE = "<="
    GE = ">="
    EQ = "=="


@dataclass(frozen=True)
class Variable:
    name: str
    kind: VarKind = VarKind.CONTINUOUS
    lower: float | None = 0.0
    upper: float | None = None


@dataclass(frozen=True)
class GPGoal:
    """Цель: sum(coeffs[v] * v) + n - p = target."""

    name: str
    coeffs: Mapping[str, float]
    target: float
    penalize_under: bool  # штрафовать n (недовыполнение)
    penalize_over: bool  # штрафовать p (перевыполнение)
    normalizer: float = 1.0


@dataclass(frozen=True)
class HardConstraint:
    name: str
    coeffs: Mapping[str, float]
    sense: Sense
    rhs: float


@dataclass
class GoalProgram:
    variables: list[Variable]
    goals: list[GPGoal]
    hard_constraints: list[HardConstraint] = field(default_factory=list)
    integer_deviations: bool = False


@dataclass(frozen=True)
class GoalResult:
    name: str
    achieved: float
    target: float
    under: float  # n
    over: float  # p


@dataclass
class GPSolution:
    feasible: bool
    objective: float | None = None
    values: dict[str, float] = field(default_factory=dict)
    goals: dict[str, GoalResult] = field(default_factory=dict)


class GPSolver(abc.ABC):
    """Порт: любой решатель, который умеет решать GoalProgram."""

    @abc.abstractmethod
    def solve(self, program: GoalProgram) -> GPSolution:
        raise NotImplementedError
