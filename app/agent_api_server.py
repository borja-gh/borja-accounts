import os

from fastapi import FastAPI

from app.agent_api import create_agent_api
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository


def resolve_db_path():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.environ.get("BORJA_ACCOUNTS_DB", os.path.join(root, "accounts.db"))


def create_app(db_path=None):
    server = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    path = resolve_db_path() if db_path is None else db_path
    server.mount("/api/v1", create_agent_api(SQLiteMovementRepository(path)))
    return server


app = create_app()
