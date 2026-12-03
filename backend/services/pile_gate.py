# -*- coding: utf-8 -*-
"""渥堆联读闸：跨表只读拼装，不替代各工序写口。"""
from __future__ import annotations
from typing import Any
from db import connect
from services.ferment_rules import readiness_from_snapshot


def _row(conn, sql: str, args: tuple = ()) -> Any:
    return conn.execute(sql, args).fetchone()


def snapshot(pile_no: str) -> dict[str, Any]:
    with connect() as conn:
        pile = _row(conn, "SELECT * FROM pile_batch WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        intake = None
        if pile:
            intake = _row(
                conn,
                "SELECT * FROM leaf_intake WHERE intake_no=? ORDER BY id DESC LIMIT 1",
                (pile["intake_no"],),
            )
        turn = _row(conn, "SELECT * FROM turn_log WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        climate = _row(conn, "SELECT * FROM climate_patrol WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        moisture = _row(conn, "SELECT * FROM moisture_test WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        judge = _row(conn, "SELECT * FROM ferment_judge WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        store = _row(conn, "SELECT * FROM dry_store WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        blend = _row(conn, "SELECT * FROM blend_seal WHERE pile_no=? ORDER BY id DESC LIMIT 1", (pile_no,))
        turn_count = conn.execute(
            "SELECT COUNT(*) AS c FROM turn_log WHERE pile_no=? AND status='已翻'", (pile_no,)
        ).fetchone()["c"]
    snap = {
        "pile_no": pile_no,
        "intake": dict(intake) if intake else None,
        "pile": dict(pile) if pile else None,
        "turn": dict(turn) if turn else None,
        "climate": dict(climate) if climate else None,
        "moisture": dict(moisture) if moisture else None,
        "judge": dict(judge) if judge else None,
        "store": dict(store) if store else None,
        "blend": dict(blend) if blend else None,
        "turn_count": int(turn_count or 0),
    }
    snap["readiness"] = readiness_from_snapshot(snap)
    snap["judge_endpoint_reconcile"] = _endpoint_reconcile(snap)
    snap["endpoint_ref"] = _endpoint_ref(snap)
    return snap


def _endpoint_reconcile(snap: dict[str, Any]) -> dict[str, Any]:
    """终点对账灯：只按实读测态/翻堆/温湿点灯，未测不得涂绿。"""
    moisture_status = (snap.get("moisture") or {}).get("status")
    turn_status = (snap.get("turn") or {}).get("status")
    climate_status = (snap.get("climate") or {}).get("status")
    tested = moisture_status in ("达标", "未达标")
    turn_ok = turn_status == "已翻"
    climate_ok = climate_status == "已巡"
    can_judge = bool(tested and turn_ok and climate_ok)
    cells = [
        {
            "code": "judge_moisture",
            "title": "水分",
            "ok": bool(tested),
            "value": moisture_status or "未测",
            "detail": "已测" if tested else "水分未测，不得判发酵终点",
        },
        {
            "code": "judge_turn",
            "title": "翻堆",
            "ok": bool(turn_ok),
            "value": turn_status or "无",
            "detail": "已翻" if turn_ok else "翻堆未齐",
        },
        {
            "code": "judge_climate",
            "title": "温湿",
            "ok": bool(climate_ok),
            "value": climate_status or "无",
            "detail": "已巡" if climate_ok else "温湿未巡",
        },
    ]
    return {
        "pile_no": snap.get("pile_no"),
        "moisture_status": moisture_status or "未测",
        "moisture_tested": bool(tested),
        "can_judge": can_judge,
        "light": "可判" if can_judge else "不可判",
        "cells": cells,
    }


def _endpoint_ref(snap: dict[str, Any]) -> dict[str, Any]:
    """终点读引用拆两轨：未测待判（未测/空白）与已达终点互不混算。"""
    moisture_status = (snap.get("moisture") or {}).get("status")
    tested = moisture_status in ("达标", "未达标")
    judge_status = (snap.get("judge") or {}).get("status")
    reached = judge_status == "已达终点"
    return {
        "pile_no": snap.get("pile_no"),
        "untested_pending": not tested,
        "reached_endpoint": reached,
        "valid_endpoint": bool(reached and tested),
        "mismatch_zh": (
            "终点行挂在水分未测上（旧账假绿），联读按未测轨处理"
            if reached and not tested
            else None
        ),
    }


def triage() -> dict[str, Any]:
    """只读阻断提示队列（页面可见中文）。"""
    hints: list[dict[str, str]] = []
    with connect() as conn:
        for row in conn.execute("SELECT * FROM leaf_intake WHERE status='待验收'").fetchall():
            hints.append({"kind": "鲜叶待验收", "ref": row["intake_no"], "text": "待验收鲜叶不得立正式渥堆批、不得开温湿巡检"})
        for row in conn.execute("SELECT * FROM pile_batch WHERE status='试堆'").fetchall():
            hints.append({"kind": "试堆", "ref": row["pile_no"], "text": "试堆禁开翻堆"})
        for row in conn.execute("SELECT * FROM pile_batch WHERE status='正式渥堆'").fetchall():
            hints.append({"kind": "正式渥堆", "ref": row["pile_no"], "text": "正式渥堆档禁回改试堆；进行中禁改目标含水工艺档"})
        for row in conn.execute("SELECT * FROM pile_batch WHERE status='已出堆'").fetchall():
            hints.append({"kind": "已出堆", "ref": row["pile_no"], "text": "已出堆禁回退渥堆中"})
        for row in conn.execute("SELECT * FROM climate_patrol WHERE status='未巡'").fetchall():
            hints.append({"kind": "温湿未巡", "ref": row["pile_no"], "text": "温湿未巡不得抽水分"})
        for row in conn.execute("SELECT * FROM moisture_test WHERE status='未测'").fetchall():
            hints.append({"kind": "水分未测", "ref": row["pile_no"], "text": "水分未测不得判发酵终点"})
        for row in conn.execute("SELECT * FROM ferment_judge WHERE status='退堆'").fetchall():
            hints.append({"kind": "退堆", "ref": row["pile_no"], "text": "退堆判定不得封存拼配样"})
        for row in conn.execute("SELECT * FROM ferment_judge WHERE status!='已达终点' OR status IS NULL").fetchall():
            if row["status"] == "退堆":
                continue
            hints.append({"kind": "终点未达", "ref": row["pile_no"], "text": "发酵未达终点禁出堆干仓"})
        for row in conn.execute("SELECT * FROM dry_store WHERE status!='已干仓'").fetchall():
            hints.append({"kind": "未干仓", "ref": row["pile_no"], "text": "未干仓禁立拼配样"})
        for row in conn.execute("SELECT * FROM blend_seal WHERE status='草稿拼配'").fetchall():
            hints.append({"kind": "草稿拼配", "ref": row["blend_no"], "text": "草稿拼配不得冒充已封存"})
        for row in conn.execute("SELECT * FROM blend_seal WHERE status='已封存'").fetchall():
            hints.append({"kind": "已封存", "ref": row["blend_no"], "text": "已封存禁回改草稿拼配"})
    return {"count": len(hints), "items": hints[:80]}


def board() -> dict[str, Any]:
    """仓内主链看板：按渥堆批汇总 readiness。"""
    with connect() as conn:
        piles = conn.execute("SELECT pile_no, status FROM pile_batch ORDER BY id").fetchall()
    cards = []
    for p in piles:
        snap = snapshot(p["pile_no"])
        cards.append({
            "pile_no": p["pile_no"],
            "status": p["status"],
            "blocked_count": snap["readiness"]["blocked_count"],
            "summary_zh": snap["readiness"]["summary_zh"],
        })
    return {"count": len(cards), "items": cards}
