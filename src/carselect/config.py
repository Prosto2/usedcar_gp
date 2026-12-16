import os


def get_db_url() -> str:
    """SQLite по умолчанию; для PostgreSQL задайте переменную окружения DATABASE_URL,
    например postgresql+psycopg2://user:pass@localhost/carselect"""
    return os.environ.get("DATABASE_URL", "sqlite:///carselect.db")


def get_solver_name() -> str:
    return os.environ.get("GP_SOLVER", "appsi_highs")


def get_secret_key() -> str:
    return os.environ.get("SECRET_KEY", "dev-secret-change-me")
