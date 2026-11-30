"""申请人自批仍成功 —— BUGFIX-05 甲路径复现（自批修锚，须先红）。

测试器：自批修锚。
口径：甲路径——自批整笔拒写，风控申请正式仍 pending，
申请人与审批人校正联查，正式簿/限额零解冻零改写。
"""
from __future__ import annotations

import json
import sqlite3

from bug_self_approve_kit import SELF_APPROVE_ANCHOR, env  # noqa: F401


def _direct(db_path, sql, args=()):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()
    return rows


def test_anchor_label():
    assert SELF_APPROVE_ANCHOR == "自批修锚"


def test_self_approve_unfreeze_is_rejected_and_pending_stays(env):
    """申请人自批解冻：整笔拒写，正式申请仍 pending，簿不得解冻。"""
    client = env["client"]
    admin = env["login"](client, "admin", "admin123")
    # 申请人 admin 对已冻结的 SLV-COLD（id=4）提起解冻申请
    body = {"code": "RSK-SELF-UF", "sleeve_id": 4, "action": "unfreeze_sleeve", "payload": {}}
    created = client.post("/api/risk/requests", headers=admin, json=body)
    assert created.status_code == 200, created.text
    rid = created.json()["id"]

    before_sleeve = _direct(env["db_path"], "SELECT status FROM sleeves WHERE id=4")[0]
    before_audit = len(_direct(env["db_path"], "SELECT id FROM audit_logs"))

    # 同一人（admin 会话）点批准 —— 必须被写口拦截
    r = client.post(f"/api/risk/requests/{rid}/approve", headers=admin)
    assert r.status_code == 409, r.text

    # 正式申请：状态零改、审批人留空、decided_at 留空
    req = _direct(env["db_path"], "SELECT * FROM risk_requests WHERE id=?", (rid,))[0]
    assert req["status"] == "pending"
    assert req["approved_by"] is None
    assert req["decided_at"] is None

    # 申请人与审批人校正联查：pending 行不得出现 requested_by=approved_by 的已决记录
    joined = _direct(
        env["db_path"],
        "SELECT rr.id FROM risk_requests rr WHERE rr.status != 'pending' "
        "AND rr.approved_by IS NOT NULL AND rr.requested_by = rr.approved_by",
    )
    assert joined == []

    # 策略簿正式状态零改（仍 frozen，零正式解冻行）
    after_sleeve = _direct(env["db_path"], "SELECT status FROM sleeves WHERE id=4")[0]
    assert after_sleeve["status"] == before_sleeve["status"] == "frozen"

    # 整笔拒写：审计不产生 approve 正式痕
    after_audit = _direct(
        env["db_path"], "SELECT action, entity_id FROM audit_logs WHERE entity='risk_request'"
    )
    assert not any(a["action"] == "approve" and str(a["entity_id"]) == str(rid) for a in after_audit)
    assert len(_direct(env["db_path"], "SELECT id FROM audit_logs")) == before_audit


def test_self_approve_raise_limit_must_not_rewrite_limits(env):
    """自批限额调整：risk_limits 正式行零改写。"""
    client = env["client"]
    admin = env["login"](client, "admin", "admin123")
    before = _direct(
        env["db_path"],
        "SELECT max_position, max_order_notional FROM risk_limits "
        "WHERE sleeve_id=3 AND instrument_id IS NULL",
    )[0]
    payload = {"max_position": 9999, "max_order_notional": 8888888}
    created = client.post(
        "/api/risk/requests",
        headers=admin,
        json={"code": "RSK-SELF-RL", "sleeve_id": 3, "action": "raise_limit", "payload": payload},
    )
    assert created.status_code == 200, created.text
    rid = created.json()["id"]

    r = client.post(f"/api/risk/requests/{rid}/approve", headers=admin)
    assert r.status_code == 409, r.text

    req = _direct(env["db_path"], "SELECT status, approved_by FROM risk_requests WHERE id=?", (rid,))[0]
    assert req["status"] == "pending" and req["approved_by"] is None
    after = _direct(
        env["db_path"],
        "SELECT max_position, max_order_notional FROM risk_limits "
        "WHERE sleeve_id=3 AND instrument_id IS NULL",
    )[0]
    assert after == before


def test_other_person_approve_still_passes(env):
    """对照组：他人（admin ≠ trader）批准必须照常落库。"""
    client = env["client"]
    trader = env["login"](client, "trader", "trader123")
    admin = env["login"](client, "admin", "admin123")
    # 种子申请 RSK-0001：trader 申请解冻 sleeve 4，仍 pending
    pending = _direct(
        env["db_path"], "SELECT id FROM risk_requests WHERE code='RSK-0001' AND status='pending'"
    )
    assert pending
    rid = pending[0]["id"]

    r = client.post(f"/api/risk/requests/{rid}/approve", headers=admin)
    assert r.status_code == 200, r.text
    req = _direct(env["db_path"], "SELECT * FROM risk_requests WHERE id=?", (rid,))[0]
    assert req["status"] == "approved"
    assert req["requested_by"] == "trader" and req["approved_by"] == "admin"
    sleeve = _direct(env["db_path"], "SELECT status FROM sleeves WHERE id=4")[0]
    assert sleeve["status"] == "active"
