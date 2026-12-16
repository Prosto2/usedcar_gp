"""Запуск: uvicorn carselect.entrypoints.main:app --reload"""
from carselect.bootstrap import bootstrap
from carselect.entrypoints.web import create_app

app = create_app(bootstrap())
