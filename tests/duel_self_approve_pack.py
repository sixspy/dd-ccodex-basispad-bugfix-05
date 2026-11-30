"""风控自批互斥压测包 duel_self_approve_pack。

N 路 admin 会话在同一屏障后同时批准同一笔 pending 风控申请，
口径：胜方落库（恰一路 200），败方只痕（余路 409 + 审计争用痕），
正式申请只允许一路改写。pytest 与命令行脚本共用本件。
"""
from __future__ import annotations

import sqlite3
import sys
import threading
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bug_self_approve_kit import fresh_db, login, make_client  # noqa: E402

CONTENDERS = 6
ROUNDS = 5
LOCK_NAME = "风控自批互斥"


def _approve(barrier: threading.Barrier, bucket: dict, idx: int, client, headers: dict, rid: int):
    barrier.wait()
    r = client.post(f"/api/risk/requests/{rid}/approve", headers=headers)
    bucket[idx] = r.status_code


def _audit_rows(db_path: Path, rid: int):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT action, actor, entity_id FROM audit_logs "
                "WHERE entity='risk_request' AND entity_id=? ORDER BY id",
                (str(rid),),
            ).fetchall()
        ]
    finally:
        conn.close()


def run_round(db_path: Path, rid: int, contenders: int = CONTENDERS) -> dict:
    clients = [make_client() for _ in range(contenders)]
    headers = [login(c, "admin", "admin123") for c in clients]
    barrier = threading.Barrier(contenders)
    bucket: dict = {}
    threads = [
        threading.Thread(target=_approve, args=(barrier, bucket, i, clients[i], headers[i], rid))
        for i in range(contenders)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    codes = [bucket[i] for i in range(contenders)]
    audits = _audit_rows(db_path, rid)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        req = dict(
            conn.execute("SELECT status, approved_by FROM risk_requests WHERE id=?", (rid,)).fetchone()
        )
    finally:
        conn.close()
    return {
        "rid": rid,
        "status_codes": codes,
        "wins": codes.count(200),
        "conflicts": codes.count(409),
        "other_errors": [c for c in codes if c not in (200, 409)],
        "formal_approve_traces": sum(1 for a in audits if a["action"] == "approve"),
        "contention_traces": sum(1 for a in audits if a["action"] == "approve_contention"),
        "final": req,
    }


def pack_run(rounds: int = ROUNDS, contenders: int = CONTENDERS) -> list[dict]:
    tmp = Path(tempfile.mkdtemp(prefix="duel_self_approve_pack_"))
    db_path = fresh_db(tmp)
    client = make_client()
    trader = login(client, "trader", "trader123")
    results = []
    for i in range(rounds):
        code = f"RSK-DUEL-{i:03d}"
        r = client.post(
            "/api/risk/requests",
            headers=trader,
            json={"code": code, "sleeve_id": 4, "action": "unfreeze_sleeve", "payload": {}},
        )
        assert r.status_code == 200, r.text
        rid = r.json()["id"]
        results.append(run_round(db_path, rid, contenders))
    return results


def main() -> int:
    results = pack_run()
    ok = True
    print(f"== {LOCK_NAME} · duel_self_approve_pack ==")
    for st in results:
        good = (
            st["wins"] == 1
            and st["conflicts"] == len(st["status_codes"]) - 1
            and not st["other_errors"]
            and st["formal_approve_traces"] == 1
            and st["contention_traces"] == len(st["status_codes"]) - 1
            and st["final"]["status"] == "approved"
        )
        ok = ok and good
        print(
            f"rid={st['rid']:>3} wins={st['wins']} conflicts={st['conflicts']} "
            f"other={st['other_errors']} formal_traces={st['formal_approve_traces']} "
            f"contention_traces={st['contention_traces']} final={st['final']['status']} "
            f"{'OK' if good else 'FAIL'}"
        )
    print("PACK", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
