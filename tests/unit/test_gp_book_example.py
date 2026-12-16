"""Проверка решателя на примере из книги (Papathanasiou & Ploskas, разд. 6.2.1).

Магазин шьёт рубашки (x1) и куртки (x2). Книга получает x1 = 81, x2 = 110 и
отклонения p1 = 2, p2 = 35, n3 = 0, p4 = 2 → z = 39. Оптимум может быть не
единственным, поэтому проверяем значение z и выполнение ограничений.
"""
from carselect.adapters.pyomo_solver import PyomoGPSolver
from carselect.domain.goal_programming import GoalProgram, GPGoal, HardConstraint, Sense, Variable, VarKind


def book_program() -> GoalProgram:
    return GoalProgram(
        variables=[Variable("x1", VarKind.INTEGER, 0), Variable("x2", VarKind.INTEGER, 0)],
        goals=[
            GPGoal("cotton", {"x1": 2, "x2": 4}, 600, penalize_under=False, penalize_over=True),
            GPGoal("linen", {"x1": 5, "x2": 3}, 700, penalize_under=False, penalize_over=True),
            GPGoal("profit", {"x1": 100, "x2": 90}, 18000, penalize_under=True, penalize_over=False),
            GPGoal("hours", {"x1": 2, "x2": 2}, 380, penalize_under=False, penalize_over=True),
        ],
        hard_constraints=[
            HardConstraint("capacity", {"x1": 1, "x2": 1}, Sense.LE, 200),
            HardConstraint("shirts", {"x1": 1}, Sense.GE, 60),
            HardConstraint("jackets", {"x2": 1}, Sense.GE, 60),
        ],
        integer_deviations=True,
    )


def test_classical_gp_reproduces_book_objective():
    sol = PyomoGPSolver().solve(book_program())
    assert sol.feasible
    assert round(sol.objective) == 39
    x1, x2 = round(sol.values["x1"]), round(sol.values["x2"])
    assert x1 + x2 <= 200 and x1 >= 60 and x2 >= 60


def test_book_solution_point_is_optimal():
    """Точка из книги (81, 110) даёт то же значение z = 39."""
    x1, x2 = 81, 110
    z = max(2 * x1 + 4 * x2 - 600, 0) + max(5 * x1 + 3 * x2 - 700, 0) \
        + max(18000 - (100 * x1 + 90 * x2), 0) + max(2 * x1 + 2 * x2 - 380, 0)
    assert z == 39


def test_infeasible_hard_constraints_reported():
    prog = book_program()
    prog.hard_constraints.append(HardConstraint("impossible", {"x1": 1}, Sense.GE, 500))
    assert PyomoGPSolver().solve(prog).feasible is False
