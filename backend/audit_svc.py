"""审计只读。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from auth import current_user
from db import connect

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("")
def list_audit(
    limit: int = 100,
    action: str | None = None,
    entity: str | None = None,
    user=Depends(current_user),
):
    # BUGFIX-05：按动作/实体过滤，支撑「正式 approve 痕 vs 败方争用痕」跨表回查
    limit = max(1, min(limit, 500))
    sql = "SELECT * FROM audit_logs WHERE 1=1"
    args: list = []
    if action:
        sql += " AND action=?"
        args.append(action)
    if entity:
        sql += " AND entity=?"
        args.append(entity)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with connect() as conn:
        rows = conn.execute(sql, args).fetchall()
        return [dict(r) for r in rows]
