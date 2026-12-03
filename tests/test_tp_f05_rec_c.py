# -*- coding: utf-8 -*-
"""F05 红测丙（争用）：同一批两名判官同时落「已达终点」只许一条成功。

两路都用独立连接、同时开写事务抢判。期望恰好一条成功，另一条被拒；
落库后同批「已达终点」行数恰为 1。

真实并发脚本见 tests/race_tp_judge_05.py（本测试为进程内双线程门控复现）。
"""
import os
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("TEAPILE_DATA", str(ROOT / ".testdata2"))

from db import connect  # noqa: E402
from seed import seed_data  # noqa: E402
from services import judge_svc  # noqa: E402

PILE = "PILE-景迈03"


def _reset() -> None:
    seed_data()
    with connect() as conn:
        conn.execute(
            "DELETE FROM ferment_judge WHERE pile_no=? AND judge_no LIKE 'F05-%'", (PILE,)
        )
        conn.commit()


def _endpoint_rows(pile: str = PILE) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, judge_no FROM ferment_judge WHERE pile_no=? AND status='已达终点'",
            (pile,),
        ).fetchall()
    return [dict(r) for r in rows]


def test_two_judges_race_endpoint_only_one_wins():
    _reset()

    # 争用前置：确保水分已测，避免用红灯当拦板；这里只测并发互斥。
    with connect() as conn:
        conn.execute(
            "UPDATE moisture_test SET status='达标' WHERE pile_no=? AND status='未测'", (PILE,)
        )
        conn.commit()

    gate = threading.Barrier(2)
    results: dict[str, str] = {}

    def jury(tag: str) -> None:
        gate.wait()
        try:
            judge_svc.create_item(
                {
                    "judge_no": f"F05-RACE-{tag}",
                    "pile_no": PILE,
                    "score": 85,
                    "rank": "达标出堆",
                    "status": "已达终点",
                },
                tag,
            )
            results[tag] = "ok"
        except ValueError as e:
            results[tag] = "refused:" + str(e)

    t1 = threading.Thread(target=jury, args=("J1",))
    t2 = threading.Thread(target=jury, args=("J2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    winners = [k for k, v in results.items() if v == "ok"]
    assert len(winners) == 1, f"同批终点只许一条，实际 {results}"
    losers = [v for k, v in results.items() if k not in winners]
    assert losers and ("已达终点" in losers[0] or "重复" in losers[0] or "争用" in losers[0]), (
        f"落败方拒因须停在终点详情，实际 {losers}"
    )

    rows = _endpoint_rows()
    assert len(rows) == 1, f"同批「已达终点」行数应为 1，实际 {rows}"


def test_legacy_duplicates_surface_and_do_not_brick_other_writes():
    """旧库已有多条「已达终点」时：唯一索引建不起来，但普通写入不得被带崩，
    详情须报 duplicate_endpoint=True。"""
    from db import DB_PATH
    import sqlite3

    with sqlite3.connect(DB_PATH) as c:
        # 还原旧库形态：先没有唯一索引，再塞两条重复终点
        c.execute("DROP INDEX IF EXISTS uq_ferment_endpoint")
        c.execute(
            "INSERT INTO ferment_judge(judge_no,pile_no,score,rank,status,note,actor,created_at,updated_at)"
            " VALUES('F05-DUP-A',?,85,'达标出堆','已达终点','x','x','t','t')", (PILE,)
        )
        c.execute(
            "INSERT INTO ferment_judge(judge_no,pile_no,score,rank,status,note,actor,created_at,updated_at)"
            " VALUES('F05-DUP-B',?,86,'达标出堆','已达终点','x','x','t','t')", (PILE,)
        )
        c.commit()

    from db import ensure_db

    ensure_db()  # 旧库重开：唯一索引建不起来，应退普通索引而不是崩

    # 普通（非终点）写入照常可用
    judge_svc.create_item(
        {"judge_no": "F05-ORDINARY", "pile_no": PILE, "score": 50, "rank": "待定", "status": "待判"},
        "dispatcher",
    )
    assert judge_svc.detail_for_pile(PILE)["duplicate_endpoint"] is True

    """串行复核：已有一条时，第二名判官再落必须被拒。"""
    _reset()
    with connect() as conn:
        conn.execute(
            "UPDATE moisture_test SET status='达标' WHERE pile_no=? AND status='未测'", (PILE,)
        )
        conn.commit()

    first = judge_svc.create_item(
        {"judge_no": "F05-DUP-1", "pile_no": PILE, "score": 85, "rank": "达标出堆", "status": "已达终点"},
        "dispatcher",
    )
    assert first["status"] == "已达终点"

    with pytest.raises(ValueError) as ei:
        judge_svc.create_item(
            {"judge_no": "F05-DUP-2", "pile_no": PILE, "score": 88, "rank": "达标出堆", "status": "已达终点"},
            "dispatcher",
        )
    assert "已达终点" in str(ei.value)
    assert len(_endpoint_rows()) == 1
