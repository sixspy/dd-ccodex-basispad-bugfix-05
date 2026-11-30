"""写路径资源锁。"""
from __future__ import annotations

import sqlite3
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import current_user
from db import connect

router = APIRouter(prefix="/api/locks", tags=["locks"])


class LockBody(BaseModel):
    resource: str
    reason: str = ""
    ttl_sec: int = 120


def acquire_lock(conn, resource: str, holder: str, reason: str = "", ttl_sec: int = 120) -> None:
    now = time.time()
    conn.execute("DELETE FROM write_locks WHERE expires_at < ?", (now,))
    row = conn.execute("SELECT * FROM write_locks WHERE resource=?", (resource,)).fetchone()
    if row and row["holder"] != holder and row["expires_at"] > now:
        raise HTTPException(409, f"资源锁定中: {resource} by {row['holder']}")
    conn.execute("DELETE FROM write_locks WHERE resource=?", (resource,))
    conn.execute(
        "INSERT INTO write_locks(resource,holder,reason,expires_at) VALUES(?,?,?,?)",
        (resource, holder, reason, now + ttl_sec),
    )


def acquire_decision_lock(
    conn, resource: str, holder: str, reason: str = "", ttl_sec: int = 120
) -> None:
    """决策写口互斥原语（风控自批互斥）。

    与 acquire_lock 的「先查后删再插」不同，这里靠 write_locks.resource
    的 UNIQUE 约束做原子占位：并发决策只有一路 INSERT 成功，败方立刻
    拿到 IntegrityError 并转 409，不允许双成。holder 须带会话标识，
    同一用户名的多个会话视为不同持锁方。
    """
    now = time.time()
    conn.execute("DELETE FROM write_locks WHERE expires_at < ?", (now,))
    try:
        conn.execute(
            "INSERT INTO write_locks(resource,holder,reason,expires_at) VALUES(?,?,?,?)",
            (resource, holder, reason, now + ttl_sec),
        )
    except sqlite3.IntegrityError:
        row = conn.execute(
            "SELECT holder FROM write_locks WHERE resource=?", (resource,)
        ).fetchone()
        owner = row["holder"] if row else "another-session"
        raise HTTPException(409, f"决策锁争用败方: {resource} by {owner}")


def release_lock(conn, resource: str, holder: str) -> None:
    conn.execute("DELETE FROM write_locks WHERE resource=? AND holder=?", (resource, holder))


@router.get("")
def list_locks(user=Depends(current_user)):
    with connect() as conn:
        rows = conn.execute("SELECT * FROM write_locks ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


@router.post("/acquire")
def api_acquire(body: LockBody, user=Depends(current_user)):
    with connect() as conn:
        acquire_lock(conn, body.resource, user["username"], body.reason, body.ttl_sec)
        conn.commit()
    return {"ok": True, "resource": body.resource, "holder": user["username"]}


@router.post("/release")
def api_release(body: LockBody, user=Depends(current_user)):
    with connect() as conn:
        release_lock(conn, body.resource, user["username"])
        conn.commit()
    return {"ok": True}
