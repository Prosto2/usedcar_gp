"""Сквозной тест через HTTP: реальная БД SQLite, Pyomo и веб-интерфейс."""
import re

import pytest
from fastapi.testclient import TestClient

from carselect.bootstrap import bootstrap
from carselect.entrypoints.web import create_app


@pytest.fixture
def client(tmp_path):
    bus = bootstrap(db_url=f"sqlite:///{tmp_path / 'test.db'}")
    return TestClient(create_app(bus))


def register(client, name="ivan"):
    return client.post("/register", data={"username": name, "password": "1234"})


def test_full_flow(client):
    assert "Каталог" in client.get("/cars").text
    r = register(client)
    assert r.status_code == 200 and "Мои цели" in r.text

    form = {
        "price_enabled": "on", "price_kind": "at_most", "price_target": "1 500 000",
        "power_enabled": "on", "power_kind": "at_least", "power_target": "120",
        "trunk_enabled": "on", "trunk_kind": "exact", "trunk_target": "500",
        "mileage_enabled": "on", "mileage_kind": "at_most", "mileage_target": "100000", "mileage_hard": "on",
        "transmissions": ["автомат", "вариатор", "робот"],
    }
    r = client.post("/profile", data=form)
    assert "Профиль сохранён" in r.text

    r = client.post("/select", data={"top_n": "5"})
    assert r.status_code == 200 and "Результат подбора" in r.text
    assert r.text.count('name="ids"') == 5
    assert "механика" not in r.text.split("Результат подбора")[1].split("Как получен")[0]

    ids = re.findall(r'name="ids" value="([^"]+)"', r.text)[:2]
    r = client.get("/compare", params=[("ids", i) for i in ids])
    assert "Сравнение автомобилей" in r.text and "★" in r.text

    assert "открыть" in client.get("/selections").text


def test_profile_validation_error(client):
    register(client)
    r = client.post("/profile", data={"price_enabled": "on", "price_kind": "exact",
                                      "price_target": "1000000", "price_hard": "on"})
    assert r.status_code == 400 and "жёстким может быть только" in r.text


def test_car_crud(client):
    register(client)
    data = dict(brand="Lada", model="Niva", year="2021", price="900000", mileage="30000",
                consumption="9.5", power="83", trunk="265", insurance="35000",
                body="кроссовер", transmission="механика", fuel="бензин", city="Тольятти")
    r = client.post("/cars/new", data=data)
    assert r.status_code == 200 and "Lada Niva (2021)" in r.text
    car_url = str(r.url)
    r = client.post(car_url + "/edit", data={**data, "price": "850000"})
    assert "850 000" in r.text
    r = client.post(car_url + "/delete")
    assert "Lada Niva" not in r.text


def test_pages_require_login(client):
    r = client.get("/profile", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
