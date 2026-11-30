"""申请人自批仍成功 —— BUGFIX-05 乙路径复现（自批修锚，须先红）。

测试器：自批修锚。
口径：乙路径——自批只允许落影子批准草案，正式申请与策略纸面簿零改；
策略簿页（sleeves_svc）禁止把影子自批当成已解冻的假绿。
本文件只点策略纸面簿服务，与甲路径写口测试分居异服务。
"""
from __future__ import annotations

import sqlite3

from bug_self_approve_kit import SELF_APPROVE_ANCHOR, env  # noqa: F401


def _direct(db_path, sql, args=()):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def test_sleeve_page_never_shows_self_approved_unfreeze_as_active(env):
    """策略簿页不得把自批解冻渲染成 active 假绿。"""
    client = env["client"]
    admin = env["login"](client, "admin", "admin123")

    created = client.post(
        "/api/risk/requests",
        headers=admin,
        json={"code": "RSK-SLEEVE-SHADOW", "sleeve_id": 4, "action": "unfreeze_sleeve", "payload": {}},
    )
    assert created.status_code == 200, created.text
    rid = created.json()["id"]

    # 自批尝试：无论接口返回什么，正式状态都不得解冻
    client.post(f"/api/risk/requests/{rid}/approve", headers=admin)

    # 策略纸面簿服务口径必须与库内正式账一致（无假绿）
    page = client.get("/api/sleeves", headers=admin)
    assert page.status_code == 200, page.text
    page_rows = {r["id"]: r for r in page.json()}
    db_rows = {r["id"]: r for r in _direct(env["db_path"], "SELECT * FROM sleeves")}
    for sid, db_row in db_rows.items():
        assert page_rows[sid]["status"] == db_row["status"]
    assert page_rows[4]["status"] == "frozen"

    detail = client.get("/api/sleeves/4", headers=admin)
    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "frozen"

    # 正式申请仍 pending；影子信息若暴露，必须显式标 shadow，不得伪装成正式解冻
    req = _direct(env["db_path"], "SELECT status, approved_by FROM risk_requests WHERE id=?", (rid,))[0]
    assert req["status"] == "pending" and req["approved_by"] is None
    assert page_rows[4]["status"] != "active"


def test_sleeve_page_flags_pending_unfreeze_without_greening(env):
    """有待复核解冻申请时，页面可提示待复核，但正式灯仍为 frozen。"""
    client = env["client"]
    trader = env["login"](client, "trader", "trader123")
    client.post(
        "/api/risk/requests",
        headers=trader,
        json={"code": "RSK-SLEEVE-PEND", "sleeve_id": 4, "action": "unfreeze_sleeve", "payload": {}},
    )
    page = client.get("/api/sleeves", headers=trader)
    row = {r["id"]: r for r in page.json()}[4]
    assert row["status"] == "frozen"
    # 待复核计数（若服务暴露）不得为 0，且绝不能据此翻绿
    if "pending_unfreeze_requests" in row:
        assert row["pending_unfreeze_requests"] >= 1
