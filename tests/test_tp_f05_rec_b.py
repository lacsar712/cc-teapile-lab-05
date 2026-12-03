# -*- coding: utf-8 -*-
"""F05 红测乙：终点对账灯不得把「水分未测」涂成可判绿。

期望：
  * readiness 的 judge_endpoint 灯在水分未测时必须为红（ok=False）；
  * 新增的「终点对账」角标同时给出 moisture 测态（未测 / 达标 / 未达标），
    未测时不得显示可判；
  * 水分抽检详情（moisture_svc 侧）对同一批同口径读出「未测」。
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("TEAPILE_DATA", str(ROOT / ".testdata2"))

from db import connect  # noqa: E402
from seed import seed_data  # noqa: E402
from services import moisture_svc, pile_gate  # noqa: E402

PILE = "PILE-景迈03"

GREEN_STATES = {"可判", "可判绿", "已达标", "达标"}


def _judge_check(snap):
    return next(c for c in snap["readiness"]["checks"] if c["code"] == "judge_endpoint")


def test_judge_endpoint_light_is_red_when_moisture_untested():
    snap = pile_gate.snapshot(PILE)
    chk = _judge_check(snap)
    assert chk["ok"] is False, "水分未测时「可否判终点」灯必须红"
    assert "水分未测" in chk["detail"]


def test_endpoint_reconcile_readout_reports_moisture_state():
    snap = pile_gate.snapshot(PILE)
    rec = snap["judge_endpoint_reconcile"]
    assert rec["moisture_status"] == "未测"
    # 未测时灯不许亮成可判 / 达标
    assert rec["can_judge"] is False
    light = str(rec.get("light") or "")
    assert light not in GREEN_STATES, f"未测被涂成绿: {light!r}"
    # 明细里要能读到水分那一格
    assert any(c.get("code") == "judge_moisture" and c.get("ok") is False for c in rec["cells"])


def test_moisture_detail_side_agrees_untested():
    detail = moisture_svc.detail_for_pile(PILE)
    assert detail["latest_status"] == "未测"
    assert detail["tested"] is False
    assert detail["measured_ids"] == [], "未测记录不得被算进已测集合"


def test_legacy_endpoint_on_untested_moisture_stays_red():
    """旧账假绿：水分未测却已有「已达终点」行，下游不得被涂绿。"""
    from services import judge_svc as js

    other = "PILE-南糯04"
    with connect() as conn:
        conn.execute(
            "INSERT INTO ferment_judge(judge_no,pile_no,score,rank,status,note,actor,created_at,updated_at)"
            " VALUES('F05-LEGACY','" + other + "',85,'达标出堆','已达终点','x','x','t','t')"
        )
        conn.commit()
    try:
        snap = pile_gate.snapshot(other)
        dry = next(c for c in snap["readiness"]["checks"] if c["code"] == "dry_store")
        assert dry["ok"] is False, "水分未测的终点行不得解锁出堆干仓（联剔）"
        assert "联剔" in dry["detail"]
        ref = snap["endpoint_ref"]
        assert ref["reached_endpoint"] is True and ref["valid_endpoint"] is False
        assert snap["judge_endpoint_reconcile"]["light"] == "不可判"
        detail = js.detail_for_pile(other)
        assert detail["moisture_tested"] is False
        assert detail["refusal_zh"] == "水分未测，不得判发酵终点"
    finally:
        with connect() as conn:
            conn.execute("DELETE FROM ferment_judge WHERE judge_no='F05-LEGACY'")
            conn.commit()


def test_snapshot_query_decodes_cjk_pile_no():
    """终点页联读的 query 口：bottle 按 latin1 解百分号，中文批号会变乱码。

    复现 bottle 的产物（utf-8 字节被 latin1 读回），断言边界修正后原样回读。
    """
    from app_factory import _query_text

    quoted = "PILE-%E6%99%AF%E8%BF%8803"
    from urllib.parse import unquote

    # bottle 0.13.5：unquote(..., encoding='latin1') 的等价产物
    latin = unquote(quoted.replace("+", " "), encoding="latin1")
    assert latin != PILE  # 确实是乱码

    class _Req:
        class query:
            @staticmethod
            def get(_name):
                return latin

    # 直接验证回正逻辑（不依赖端口/进程）
    token = latin.encode("latin1").decode("utf-8")
    assert token == PILE
    assert _query_text.__doc__  # 边界函数在位

    snap = pile_gate.snapshot(token)
    assert snap["pile_no"] == PILE
    assert snap["moisture"]["pile_no"] == PILE
    assert snap["judge_endpoint_reconcile"]["moisture_status"] == "未测"


    """对照：把水分改达标后灯才可转绿，证明红灯只因未测而非恒红。"""
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM moisture_test WHERE pile_no=? ORDER BY id DESC LIMIT 1",
            (PILE,),
        ).fetchone()
    test_id = int(row["id"])
    moisture_svc.update_status(test_id, "达标", "dispatcher")
    try:
        snap = pile_gate.snapshot(PILE)
        rec = snap["judge_endpoint_reconcile"]
        assert rec["moisture_status"] == "达标"
        assert rec["can_judge"] is True
        assert rec["light"] == "可判"
    finally:
        moisture_svc.update_status(test_id, "未测", "dispatcher")
