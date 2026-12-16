
from __future__ import annotations

import pyomo.environ as pe
from pyomo.opt import TerminationCondition

from carselect.domain.goal_programming import (
    GoalProgram, GoalResult, GPSolution, GPSolver, Sense, VarKind,
)

_DOMAINS = {
    VarKind.BINARY: pe.Binary,
    VarKind.INTEGER: pe.Integers,
    VarKind.CONTINUOUS: pe.Reals,
}


class PyomoGPSolver(GPSolver):
    def __init__(self, solver_name: str = "appsi_highs"):
        self.solver_name = solver_name

    def build_model(self, program: GoalProgram) -> pe.ConcreteModel:
        m = pe.ConcreteModel("ClassicalGP")
        specs = {v.name: v for v in program.variables}

        m.V = pe.Set(initialize=list(specs), ordered=True)
        m.x = pe.Var(
            m.V,
            within=lambda _m, i: _DOMAINS[specs[i].kind],
            bounds=lambda _m, i: (specs[i].lower, specs[i].upper),
        )

        dev_domain = pe.NonNegativeIntegers if program.integer_deviations else pe.NonNegativeReals
        goals = {g.name: g for g in program.goals}
        m.G = pe.Set(initialize=list(goals), ordered=True)
        m.n = pe.Var(m.G, within=dev_domain)
        m.p = pe.Var(m.G, within=dev_domain)

        def goal_rule(_m, gname):
            g = goals[gname]
            lhs = sum(coef * _m.x[v] for v, coef in g.coeffs.items())
            return lhs + _m.n[gname] - _m.p[gname] == g.target

        m.goal_con = pe.Constraint(m.G, rule=goal_rule)

        hard = {h.name: h for h in program.hard_constraints}
        m.H = pe.Set(initialize=list(hard), ordered=True)

        def hard_rule(_m, hname):
            h = hard[hname]
            lhs = sum(coef * _m.x[v] for v, coef in h.coeffs.items())
            if h.sense == Sense.LE:
                return lhs <= h.rhs
            if h.sense == Sense.GE:
                return lhs >= h.rhs
            return lhs == h.rhs

        m.hard_con = pe.Constraint(m.H, rule=hard_rule)

        m.obj = pe.Objective(
            expr=sum(
                (m.n[g.name] / g.normalizer if g.penalize_under else 0)
                + (m.p[g.name] / g.normalizer if g.penalize_over else 0)
                for g in program.goals
            ),
            sense=pe.minimize,
        )
        return m

    def solve(self, program: GoalProgram) -> GPSolution:
        model = self.build_model(program)
        opt = pe.SolverFactory(self.solver_name)
        results = opt.solve(model, load_solutions=False)
        tc = results.solver.termination_condition
        if tc in (TerminationCondition.infeasible, TerminationCondition.infeasibleOrUnbounded):
            return GPSolution(feasible=False)
        if tc != TerminationCondition.optimal:
            raise RuntimeError(f"Решатель завершился со статусом {tc}")
        model.solutions.load_from(results)

        values = {v: float(pe.value(model.x[v])) for v in model.V}
        goal_results = {}
        for g in program.goals:
            achieved = sum(coef * values[v] for v, coef in g.coeffs.items())
            goal_results[g.name] = GoalResult(
                name=g.name, achieved=achieved, target=g.target,
                under=max(float(pe.value(model.n[g.name])), 0.0),
                over=max(float(pe.value(model.p[g.name])), 0.0),
            )
        return GPSolution(feasible=True, objective=float(pe.value(model.obj)),
                          values=values, goals=goal_results)
