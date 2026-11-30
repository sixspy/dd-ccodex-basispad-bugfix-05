"""风控自批互斥 —— BUGFIX-05 并发争用复现（自批修锚，须先红）。

测试器：自批修锚。
两路及以上 admin 会话同屏障抢批同一笔 pending 申请：
无锁双成（多胜）即红；修复口径为胜方落库、败方只痕，
争用互斥与甲乙自批口径拆开，互不替代。
"""
from __future__ import annotations

import sqlite3

from bug_self_approve_kit import SELF_APPROVE_ANCHOR, env  # noqa: F401
from duel_self_approve_pack import LOCK_NAME, pack_run, run_round


def test_lock_name_anchor():
    assert LOCK_NAME == "风控自批互斥"


def test_single_round_one_winner_losers_only_trace(env):
    """单轮 6 路抢批：恰一胜，败方 409 且只留争用痕。"""
    client = env["client"]
    trader = env["login"](client, "trader", "trader123")
    created = client.post(
        "/api/risk/requests",
        headers=trader,
        json={"code": "RSK-RACE-ONE", "sleeve_id": 4, "action": "unfreeze_sleeve", "payload": {}},
    )
    assert created.status_code == 200, created.text
    rid = created.json()["id"]

    st = run_round(env["db_path"], rid, contenders=6)

    assert st["other_errors"] == [], st
    assert st["wins"] == 1, f"无锁双成：{st}"
    assert st["conflicts"] == 5
    assert st["formal_approve_traces"] == 1
    # 败方只痕：争用痕数量等于败方数，正式 approve 痕仍只有一条
    assert st["contention_traces"] == 5
    assert st["final"]["status"] == "approved"
    assert st["final"]["approved_by"] == "admin"

    # 正式申请只被一路改写：库里唯一且终态 approved
    conn = sqlite3.connect(env["db_path"])
    conn.row_factory = sqlite3.Row
    try:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT status, approved_by FROM risk_requests WHERE id=?", (rid,)
            ).fetchall()
        ]
    finally:
        conn.close()
    assert len(rows) == 1 and rows[0]["status"] == "approved"


def test_duel_pack_all_rounds_single_winner():
    """压测命令同构：多轮多胜即失败，红齐前禁止改锁服务。"""
    results = pack_run(rounds=5, contenders=6)
    assert len(results) == 5
    for st in results:
        assert st["other_errors"] == [], st
        assert st["wins"] == 1, f"两路抢「{LOCK_NAME}」无锁双成：{st}"
        assert st["conflicts"] == len(st["status_codes"]) - 1
        assert st["formal_approve_traces"] == 1
        assert st["contention_traces"] == len(st["status_codes"]) - 1
