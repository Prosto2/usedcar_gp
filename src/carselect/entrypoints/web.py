"""Веб-интерфейс (FastAPI + шаблоны Jinja2). Точка запуска — carselect.entrypoints.main"""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from carselect import config, views
from carselect.domain import commands, model
from carselect.service_layer.messagebus import MessageBus

BASE = Path(__file__).parent
templates = Jinja2Templates(directory=BASE / "templates")
templates.env.globals.update(
    PARAMETERS=model.PARAMETERS, BODY_TYPES=model.BODY_TYPES,
    TRANSMISSIONS=model.TRANSMISSIONS, FUELS=model.FUELS, GoalKind=model.GoalKind,
)


def fmt(value) -> str:
    """12345678.0 → '12 345 678'; 6.5 → '6.5'."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, float) and not value.is_integer():
        return f"{value:.1f}".replace(".", ",")
    return f"{int(value):,}".replace(",", " ")


templates.env.filters["fmt"] = fmt

CAR_INT_FIELDS = ("year", "price", "mileage", "power", "trunk", "insurance")
CAR_TEXT_FIELDS = ("brand", "model", "body", "transmission", "fuel", "city", "description")


def create_app(bus: MessageBus) -> FastAPI:
    app = FastAPI(title="Подбор б/у автомобиля — Goal Programming")
    app.add_middleware(SessionMiddleware, secret_key=config.get_secret_key())
    app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
    uow = bus.uow

    def current_user(request: Request):
        uid = request.session.get("user_id")
        return views.user(uow, uid) if uid else None

    def render(request: Request, name: str, status_code: int = 200, **ctx):
        ctx.setdefault("user", current_user(request))
        return templates.TemplateResponse(request, name, ctx, status_code=status_code)

    def need_login(request: Request):
        return RedirectResponse("/login?next=" + request.url.path, status_code=303)

    # ------------------------------ главная / вход ------------------------
    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return render(request, "index.html", cars_count=len(views.catalog(uow)))

    @app.get("/register", response_class=HTMLResponse)
    def register_form(request: Request):
        return render(request, "register.html")

    @app.post("/register", response_class=HTMLResponse)
    async def register(request: Request):
        form = await request.form()
        user_id = uuid.uuid4().hex[:12]
        try:
            bus.handle(commands.RegisterUser(user_id, form.get("username", ""), form.get("password", "")))
        except model.DomainError as exc:
            return render(request, "register.html", error=str(exc), status_code=400)
        request.session["user_id"] = user_id
        return RedirectResponse("/profile", status_code=303)

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request, next: str = "/profile"):
        return render(request, "login.html", next=next)

    @app.post("/login", response_class=HTMLResponse)
    async def login(request: Request):
        form = await request.form()
        user = views.user_by_name(uow, (form.get("username") or "").strip())
        if user is None or not user.check_password(form.get("password") or ""):
            return render(request, "login.html", error="Неверное имя или пароль",
                          next=form.get("next", "/profile"), status_code=400)
        request.session["user_id"] = user.id
        nxt = form.get("next") or "/profile"
        return RedirectResponse(nxt if nxt.startswith("/") else "/profile", status_code=303)

    @app.get("/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/", status_code=303)

    # ------------------------------ профиль (цели) ------------------------
    @app.get("/profile", response_class=HTMLResponse)
    def profile(request: Request):
        user = current_user(request)
        if not user:
            return need_login(request)
        return render(request, "profile.html", rows=_goal_rows(user.goals), filters=user.filters)

    @app.post("/profile", response_class=HTMLResponse)
    async def save_profile(request: Request):
        user = current_user(request)
        if not user:
            return need_login(request)
        form = await request.form()
        goals, raw = [], {}
        for key in model.PARAMETERS:
            raw[key] = {
                "enabled": form.get(f"{key}_enabled") == "on",
                "target": form.get(f"{key}_target", ""),
                "kind": form.get(f"{key}_kind", "at_most"),
                "hard": form.get(f"{key}_hard") == "on",
            }
            if raw[key]["enabled"]:
                try:
                    target = float(str(raw[key]["target"]).replace(" ", "").replace(",", "."))
                except ValueError:
                    target = 0
                goals.append({"param": key, "target": target, "kind": raw[key]["kind"], "hard": raw[key]["hard"]})
        filters = {
            "bodies": form.getlist("bodies"),
            "transmissions": form.getlist("transmissions"),
            "fuels": form.getlist("fuels"),
        }
        try:
            bus.handle(commands.UpdatePreferences(user.id, goals, filters))
        except model.DomainError as exc:
            return render(request, "profile.html", error=str(exc), rows=_raw_rows(raw),
                          filters=model.Filters.from_dict(filters), status_code=400)
        return render(request, "profile.html", message="Профиль сохранён",
                      rows=_goal_rows(views.user(uow, user.id).goals),
                      filters=model.Filters.from_dict(filters))

    # ------------------------------ подбор (GP) ---------------------------
    @app.post("/select")
    async def run_selection(request: Request):
        user = current_user(request)
        if not user:
            return need_login(request)
        form = await request.form()
        top_n = max(1, min(int(form.get("top_n") or 10), 50))
        selection_id = uuid.uuid4().hex[:12]
        try:
            bus.handle(commands.RunSelection(selection_id, user.id, top_n))
        except model.DomainError as exc:
            return render(request, "profile.html", error=str(exc),
                          rows=_goal_rows(user.goals), filters=user.filters, status_code=400)
        return RedirectResponse(f"/selections/{selection_id}", status_code=303)

    @app.get("/selections", response_class=HTMLResponse)
    def selections(request: Request):
        user = current_user(request)
        if not user:
            return need_login(request)
        return render(request, "selections.html", items=views.history(uow, user.id))

    @app.get("/selections/{selection_id}", response_class=HTMLResponse)
    def selection(request: Request, selection_id: str):
        user = current_user(request)
        sel = views.selection(uow, selection_id)
        if sel is None or not user or sel.user_id != user.id:
            return render(request, "error.html", message="Подбор не найден", status_code=404)
        soft = [g for g in sel.goals if not g.hard]
        hard = [g for g in sel.goals if g.hard]
        max_score = max((r.score_pct for r in sel.results), default=0) or 1
        # одна колонка на каждую цель (мягкую и жёсткую), в порядке профиля
        rows = []
        for r in sel.results:
            by_param = {o.param: o for o in r.outcomes}
            rows.append((r, [by_param.get(g.param) for g in sel.goals]))
        return render(request, "selection.html", sel=sel, soft=soft, hard=hard,
                      max_score=max_score, columns=sel.goals, rows=rows)

    # ------------------------------ каталог -------------------------------
    @app.get("/cars", response_class=HTMLResponse)
    def cars(request: Request, brand: str = "", body: str = "", transmission: str = "",
             fuel: str = "", price_max: str = "", sort: str = "price", order: str = "asc"):
        pmax = int(price_max) if price_max.isdigit() else None
        items = views.catalog(uow, brand, body, transmission, fuel, pmax, sort, order)
        q = dict(brand=brand, body=body, transmission=transmission, fuel=fuel,
                 price_max=price_max, sort=sort, order=order)
        return render(request, "cars.html", cars=items, q=q, brands=views.brands(uow))

    @app.get("/cars/new", response_class=HTMLResponse)
    def new_car_form(request: Request):
        if not current_user(request):
            return need_login(request)
        return render(request, "car_form.html", car=None, values={})

    @app.post("/cars/new", response_class=HTMLResponse)
    async def new_car(request: Request):
        if not current_user(request):
            return need_login(request)
        form = await request.form()
        car_id = uuid.uuid4().hex[:8]
        try:
            bus.handle(commands.AddCar(car_id, _car_fields(form)))
        except (model.DomainError, ValueError) as exc:
            return render(request, "car_form.html", car=None, values=dict(form),
                          error=_error_text(exc), status_code=400)
        return RedirectResponse(f"/cars/{car_id}", status_code=303)

    @app.get("/compare", response_class=HTMLResponse)
    def compare(request: Request):
        ids = request.query_params.getlist("ids")
        items = views.cars_by_ids(uow, ids)
        return render(request, "compare.html", cars=items, current_year=_year())

    @app.get("/cars/{car_id}", response_class=HTMLResponse)
    def car_detail(request: Request, car_id: str):
        car = views.car(uow, car_id)
        if car is None:
            return render(request, "error.html", message="Автомобиль не найден", status_code=404)
        return render(request, "car_detail.html", car=car, current_year=_year())

    @app.get("/cars/{car_id}/edit", response_class=HTMLResponse)
    def edit_car_form(request: Request, car_id: str):
        if not current_user(request):
            return need_login(request)
        car = views.car(uow, car_id)
        if car is None:
            return render(request, "error.html", message="Автомобиль не найден", status_code=404)
        values = {k: getattr(car, k) for k in CAR_INT_FIELDS + CAR_TEXT_FIELDS + ("consumption",)}
        return render(request, "car_form.html", car=car, values=values)

    @app.post("/cars/{car_id}/edit", response_class=HTMLResponse)
    async def edit_car(request: Request, car_id: str):
        if not current_user(request):
            return need_login(request)
        form = await request.form()
        try:
            bus.handle(commands.UpdateCar(car_id, _car_fields(form)))
        except (model.DomainError, ValueError) as exc:
            return render(request, "car_form.html", car=views.car(uow, car_id), values=dict(form),
                          error=_error_text(exc), status_code=400)
        return RedirectResponse(f"/cars/{car_id}", status_code=303)

    @app.post("/cars/{car_id}/delete")
    def delete_car(request: Request, car_id: str):
        if not current_user(request):
            return need_login(request)
        try:
            bus.handle(commands.DeleteCar(car_id))
        except model.DomainError as exc:
            return render(request, "error.html", message=str(exc), status_code=404)
        return RedirectResponse("/cars", status_code=303)

    return app


def _year() -> int:
    from datetime import date
    return date.today().year


def _error_text(exc: Exception) -> str:
    return str(exc) if isinstance(exc, model.DomainError) else "Проверьте числовые поля"


def _car_fields(form) -> dict:
    fields = {k: int(str(form.get(k, "")).replace(" ", "")) for k in CAR_INT_FIELDS}
    fields["consumption"] = float(str(form.get("consumption", "")).replace(",", "."))
    fields.update({k: (form.get(k) or "").strip() for k in CAR_TEXT_FIELDS})
    return fields



def _goal_rows(goals: list[model.Goal]) -> list[dict]:
    """Строки формы целей: по одной на каждый параметр автомобиля."""
    by_param = {g.param: g for g in goals}
    defaults = {g.param: g for g in model.DEFAULT_GOALS}
    rows = []
    for key, param in model.PARAMETERS.items():
        g = by_param.get(key)
        base = g or defaults[key]
        rows.append({"param": param, "enabled": g is not None, "target": base.target,
                     "kind": base.kind.value, "hard": base.hard if g else False})
    return rows


def _raw_rows(raw: dict) -> list[dict]:
    return [{"param": model.PARAMETERS[k], **v} for k, v in raw.items()]
