
from __future__ import annotations

from carselect.domain.goal_programming import (
    GoalProgram, GPGoal, GPSolver, HardConstraint, Sense, Variable, VarKind,
)
from carselect.domain.model import Car, DomainError, Filters, Goal, GoalKind, GoalOutcome, RankedCar


class NoSuitableCars(DomainError):
    pass


def _var(car: Car) -> str:
    return f"x_{car.id}"


def build_goal_program(cars: list[Car], goals: list[Goal], current_year: int,
                       excluded: set[str] = frozenset()) -> GoalProgram:
    variables = [Variable(_var(c), VarKind.BINARY, 0, 1) for c in cars]
    hard = [HardConstraint("choose_one", {_var(c): 1.0 for c in cars}, Sense.EQ, 1.0)]
    gp_goals: list[GPGoal] = []
    for g in goals:
        coeffs = {_var(c): c.param(g.param, current_year) for c in cars}
        if g.hard:
            sense = Sense.LE if g.kind == GoalKind.AT_MOST else Sense.GE
            hard.append(HardConstraint(f"hard_{g.param}", coeffs, sense, g.target))
        else:
            gp_goals.append(GPGoal(
                name=g.param, coeffs=coeffs, target=g.target,
                penalize_under=g.penalize_under, penalize_over=g.penalize_over,
                normalizer=g.target,
            ))
    for car in cars:
        if car.id in excluded:
            hard.append(HardConstraint(f"exclude_{car.id}", {_var(car): 1.0}, Sense.EQ, 0.0))
    return GoalProgram(variables=variables, goals=gp_goals, hard_constraints=hard)


def rank_cars(cars: list[Car], goals: list[Goal], filters: Filters, solver: GPSolver,
              current_year: int, top_n: int = 10) -> list[RankedCar]:
    candidates = [c for c in cars if filters.accepts(c)]
    if not candidates:
        raise NoSuitableCars("Ни один автомобиль не подходит под выбранные кузов / КПП / топливо")
    soft = [g for g in goals if not g.hard]
    if not soft:
        raise DomainError("Нужна хотя бы одна мягкая цель")

    by_var = {_var(c): c for c in candidates}
    excluded: set[str] = set()
    ranking: list[RankedCar] = []
    for rank in range(1, min(top_n, len(candidates)) + 1):
        program = build_goal_program(candidates, goals, current_year, excluded)
        solution = solver.solve(program)
        if not solution.feasible:
            break
        chosen = next(by_var[v] for v, val in solution.values.items() if v in by_var and val > 0.5)
        outcomes = []
        for g in goals:
            if g.hard:
                outcomes.append(GoalOutcome(
                    param=g.param, achieved=chosen.param(g.param, current_year), target=g.target,
                    kind=g.kind.value, under=0.0, over=0.0, penalty_pct=0.0, hard=True,
                ))
                continue
            r = solution.goals[g.param]
            penalty = ((r.under if g.penalize_under else 0) + (r.over if g.penalize_over else 0)) / g.target
            outcomes.append(GoalOutcome(
                param=g.param, achieved=chosen.param(g.param, current_year), target=g.target,
                kind=g.kind.value, under=round(r.under, 6), over=round(r.over, 6),
                penalty_pct=round(100 * penalty, 4),
            ))
        ranking.append(RankedCar(
            rank=rank, car_id=chosen.id, car_title=chosen.title,
            score_pct=round(100 * solution.objective, 4), outcomes=tuple(outcomes),
        ))
        excluded.add(chosen.id)

    if not ranking:
        raise NoSuitableCars(
            "Жёсткие ограничения невыполнимы: ни один автомобиль им не удовлетворяет. "
            "Ослабьте их или сделайте мягкими целями."
        )
    return ranking
