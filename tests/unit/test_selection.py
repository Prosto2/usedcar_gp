import pytest

from carselect.adapters.pyomo_solver import PyomoGPSolver
from carselect.domain.model import Car, DomainError, Filters, Goal, GoalKind, User
from carselect.domain.selection import NoSuitableCars, rank_cars
from carselect.seed import CARS, FIELDS

YEAR = 2026


def make_car(id, **kw):
    base = dict(brand="Test", model=id, year=2020, price=1_000_000, mileage=50_000, consumption=7.0,
                power=120, trunk=450, insurance=40_000, body="седан", transmission="автомат", fuel="бензин")
    base.update(kw)
    return Car(id=id, **base)


def catalog():
    return [Car(id=f"c{i}", **dict(zip(FIELDS, row))) for i, row in enumerate(CARS)]


def closed_form_score(car, goals):
    """При выборе одного автомобиля z считается напрямую — сверяем с решателем."""
    z = 0.0
    for g in goals:
        a = car.param(g.param, YEAR)
        under, over = max(g.target - a, 0), max(a - g.target, 0)
        z += (under if g.penalize_under else 0) / g.target + (over if g.penalize_over else 0) / g.target
    return 100 * z


def test_car_that_meets_all_goals_ranks_first_with_zero_score():
    cars = [make_car("ideal", price=900_000), make_car("pricey", price=2_000_000)]
    goals = [Goal("price", 1_000_000, GoalKind.AT_MOST), Goal("power", 100, GoalKind.AT_LEAST)]
    ranking = rank_cars(cars, goals, Filters(), PyomoGPSolver(), YEAR)
    assert [r.car_id for r in ranking] == ["ideal", "pricey"]
    assert ranking[0].score_pct == 0
    assert ranking[1].score_pct == pytest.approx(100.0)  # цена превышена на 100%


def test_ranking_matches_closed_form_on_seed_catalog():
    goals = [
        Goal("price", 1_800_000, GoalKind.AT_MOST), Goal("mileage", 80_000, GoalKind.AT_MOST),
        Goal("age", 6, GoalKind.AT_MOST), Goal("consumption", 7, GoalKind.AT_MOST),
        Goal("power", 130, GoalKind.AT_LEAST), Goal("trunk", 450, GoalKind.EXACT),
        Goal("insurance", 55_000, GoalKind.AT_MOST),
    ]
    cars = catalog()
    ranking = rank_cars(cars, goals, Filters(), PyomoGPSolver(), YEAR, top_n=8)
    expected = sorted(closed_form_score(c, goals) for c in cars)[:8]
    assert [r.score_pct for r in ranking] == pytest.approx(expected, abs=1e-3)
    scores = [r.score_pct for r in ranking]
    assert scores == sorted(scores)
    assert len({r.car_id for r in ranking}) == 8


def test_hard_constraint_excludes_cars():
    cars = catalog()
    goals = [Goal("price", 1_500_000, GoalKind.AT_MOST, hard=True), Goal("power", 150, GoalKind.AT_LEAST)]
    ranking = rank_cars(cars, goals, Filters(), PyomoGPSolver(), YEAR, top_n=50)
    by_id = {c.id: c for c in cars}
    assert ranking and all(by_id[r.car_id].price <= 1_500_000 for r in ranking)
    assert len(ranking) == sum(c.price <= 1_500_000 for c in cars)


def test_infeasible_hard_constraints_raise():
    goals = [Goal("price", 100_000, GoalKind.AT_MOST, hard=True), Goal("power", 150, GoalKind.AT_LEAST)]
    with pytest.raises(NoSuitableCars):
        rank_cars(catalog(), goals, Filters(), PyomoGPSolver(), YEAR)


def test_filters_applied():
    goals = [Goal("price", 2_000_000, GoalKind.AT_MOST)]
    ranking = rank_cars(catalog(), goals, Filters(fuels=("дизель",)), PyomoGPSolver(), YEAR)
    assert {r.car_title.split()[0] for r in ranking} == {"Audi", "Volvo"}


def test_goal_validation():
    with pytest.raises(DomainError):
        Goal("price", 0, GoalKind.AT_MOST)
    with pytest.raises(DomainError):
        Goal("price", 100, GoalKind.EXACT, hard=True)
    user = User.register("u", "ivan", "1234")
    with pytest.raises(DomainError):
        user.set_preferences([Goal("price", 100, GoalKind.AT_MOST, hard=True)], Filters())
