"""Pytest configuration and isolated test database fixtures."""

import os
import tempfile
from collections.abc import Generator

from cryptography.fernet import Fernet

# Configure isolated test environment BEFORE importing app modules
_TEST_DB_FILE = os.path.join(tempfile.gettempdir(), "replyflow_test_suite.db")
os.environ["ENVIRONMENT"] = "test"
os.environ["ENABLE_BACKGROUND_WORKERS"] = "false"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_FILE}"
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
from app.core.database import Base, SessionLocal, engine
from app.main import app


get_settings.cache_clear()


@pytest.fixture(autouse=True)
def fresh_database() -> Generator[None, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(app, follow_redirects=False) as tc:
        yield tc


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
