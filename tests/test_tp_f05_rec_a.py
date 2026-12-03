# -*- coding: utf-8 -*-
"""F05 红测甲：水分未测仍能落「已达终点」且终点行数变多。

夹具：PILE-景迈03 最新水分记录为「未测」（seed MS-02）。
期望：终点写口（新建 / 改态）都必须拒绝并回刷「水分未测不得判发酵终点」；
      拒绝后同批「已达终点」行数不得增加。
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
from services import judge_svc  # noqa: E402

PILE = "PILE-景迈03"
MARK = "F05-%"


def _reset() -> None:
    seed_data()
    with connect() as conn:
        conn.execute(
            "DELETE FROM ferment_judge WHERE pile_no=? AND judge_no LIKE ?", (PILE, MARK)
        )
        conn.execute(
            "DELETE FROM moisture_test WHERE pile_no=? AND test_no LIKE ?", (PILE, MARK)
        )
        conn.commit()


def _endpoint_count(pile: str = PILE) -> int:
    with connect() as conn:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM ferment_judge WHERE pile_no=? AND status='已达终点'",
            (pile,),
        ).fetchone()["c"]


def _latest_moisture(pile: str = PILE) -> str | None:
    with connect() as conn:
        r = conn.execute(
            "SELECT status FROM moisture_test WHERE pile_no=? ORDER BY id DESC LIMIT 1",
            (pile,),
        ).fetchone()
    return str(r["status"]) if r and r["status"] else None


def test_untested_moisture_blocks_new_endpoint_judge():
    _reset()
    assert _latest_moisture() == "未测"
    before = _endpoint_count()

    with pytest.raises(ValueError) as ei:
        judge_svc.create_item(
            {
                "judge_no": "F05-A-CREATE",
                "pile_no": PILE,
                "score": 85,
                "rank": "达标出堆",
                "status": "已达终点",
            },
            "dispatcher",
        )
    assert "水分未测" in str(ei.value)
    assert _endpoint_count() == before, "水分未测时「已达终点」行数不得变多"


def test_untested_moisture_blocks_promoting_existing_judge():
    _reset()
    rows = judge_svc.list_items(500)
    target = next(
        (r for r in rows if r["pile_no"] == PILE and r["status"] == "退堆"), None
    )
    assert target, "夹具缺 PILE-景迈03 退堆记录"

    with pytest.raises(ValueError) as ei:
        judge_svc.update_status(target["id"], "已达终点", "dispatcher")
    assert "水分未测" in str(ei.value)
    assert _endpoint_count() == 0
    assert judge_svc.get_item(target["id"])["status"] == "退堆", "拒绝后原行不得改态"
