"""Pytest configuration using an isolated mongomock database (no external Atlas needed for CI)."""

import os
from collections.abc import Generator

import mongomock
from cryptography.fernet import Fernet

os.environ["ENVIRONMENT"] = "test"
os.environ["ENABLE_BACKGROUND_WORKERS"] = "false"
os.environ["MONGODB_URL"] = "mongodb://localhost:27017/replyflow_test"
os.environ["MONGODB_DB_NAME"] = "replyflow_test"
os.environ["SECRET_KEY"] = "test-secret-key-at-least-32-characters-long-123456"
os.environ["ENCRYPTION_KEY"] = Fernet.generate_key().decode("utf-8")
os.environ["META_APP_ID"] = "1234567890"
os.environ["META_APP_SECRET"] = "test_meta_app_secret_xyz"
os.environ["META_REDIRECT_URI"] = "http://localhost:3000/api/instagram/callback"
os.environ["META_WEBHOOK_VERIFY_TOKEN"] = "test_verify_token_abc"
os.environ["META_GRAPH_API_VERSION"] = "v25.0"

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import set_database_override
from app.main import app

get_settings.cache_clear()


@pytest.fixture(autouse=True)
def fresh_mongo_db() -> Generator[mongomock.Database, None, None]:
    mock_client = mongomock.MongoClient(tz_aware=True)
    db = mock_client["replyflow_test"]
    set_database_override(db)
    yield db
    set_database_override(None)
    mock_client.close()


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(app, follow_redirects=False) as tc:
        yield tc


@pytest.fixture
def db_session(fresh_mongo_db):
    return fresh_mongo_db
