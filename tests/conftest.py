"""Pytest fixtures for ashare-studio (isolated SQLite DB + FastAPI TestClient)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ashare_studio.app import create_app
from ashare_studio.config import StudioSettings
from ashare_studio.security import BOOTSTRAP_PATH, SESSION_HEADER


@pytest.fixture()
def studio_client(tmp_path):
    settings = StudioSettings.from_env(data_dir=tmp_path / "中文数据目录")
    app = create_app(settings)
    with TestClient(app) as client:
        tok = client.get(BOOTSTRAP_PATH).json()["session_token"]
        yield client, {SESSION_HEADER: tok}, settings
