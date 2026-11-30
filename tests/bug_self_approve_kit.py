"""BUGFIX-05 自批消缺复现夹具公共件。

每个用例拿到独立临时库与 TestClient，互不污染；
正式库 data/app.db 不参与复现。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

import db as dbmod  # noqa: E402
from app import app  # noqa: E402

SELF_APPROVE_ANCHOR = "自批修锚"


def fresh_db(tmp_path: Path) -> Path:
    """切到全新临时库并完成建表+种子。"""
    path = tmp_path / "bugfix05_case.db"
    if path.exists():
        path.unlink()
    dbmod.DB_PATH = path
    dbmod.init_db()
    return path


def make_client() -> TestClient:
    return TestClient(app)


def login(client: TestClient, username: str, password: str) -> dict:
    r = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def env(tmp_path):
    """每函数一库，返回客户端工厂、登录助手与库路径。"""
    db_path = fresh_db(tmp_path)
    return {
        "db_path": db_path,
        "client": make_client(),
        "login": login,
    }
