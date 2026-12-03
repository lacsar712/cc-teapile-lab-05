#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""race_tp_judge_05：双路抢判脚本（同批两名判官同时落「已达终点」）。

用法：
    TEAPILE_DATA=/tmp/race05 python race_tp_judge_05.py [--pile PILE-景迈03]

退出码 0 = 恰一路成功、库里同批终点恰一条；1 = 互斥失守。

实现：先播种，再把水分置「达标」（本脚本只证并发互斥，另由红测甲证未测拦截），
然后用两个独立进程各开独立 SQLite 连接，经启动门控同时写入。
"""
from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

PILE_DEFAULT = "PILE-景迈03"


def _jury(tag: str, pile: str, start_ts: float, q) -> None:
    # 子进程内重新导入，确保各自独立连接
    from services import judge_svc

    while time.time() < start_ts:  # 门控：两路同刻放行
        time.sleep(0.001)
    try:
        judge_svc.create_item(
            {
                "judge_no": f"RACE05-{tag}",
                "pile_no": pile,
                "score": 85,
                "rank": "达标出堆",
                "status": "已达终点",
            },
            tag,
        )
        q.put((tag, "ok", ""))
    except ValueError as e:
        q.put((tag, "refused", str(e)))
    except Exception as e:  # pragma: no cover - 诊断用
        q.put((tag, "error", f"{type(e).__name__}: {e}"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pile", default=PILE_DEFAULT)
    args = ap.parse_args()

    from db import connect
    from seed import seed_data

    seed_data()
    with connect() as conn:
        conn.execute("DELETE FROM ferment_judge WHERE judge_no LIKE 'RACE05-%'")
        conn.execute(
            "DELETE FROM ferment_judge WHERE pile_no=? AND status='已达终点'", (args.pile,)
        )
        conn.execute(
            "UPDATE moisture_test SET status='达标' WHERE pile_no=? AND status='未测'",
            (args.pile,),
        )
        conn.commit()

    start_ts = time.time() + 0.5
    q = mp.Queue()
    procs = [
        mp.Process(target=_jury, args=(tag, args.pile, start_ts, q), name=f"judge-{tag}")
        for tag in ("J1", "J2")
    ]
    for p in procs:
        p.start()
    for p in procs:
        p.join(10)

    results = [q.get(timeout=2) for _ in range(len(procs)) if not q.empty()]
    with connect() as conn:
        rows = conn.execute(
            "SELECT judge_no FROM ferment_judge WHERE pile_no=? AND status='已达终点'",
            (args.pile,),
        ).fetchall()

    ok = [r for r in results if r[1] == "ok"]
    print(f"results={results}")
    print(f"endpoint_rows={[r['judge_no'] for r in rows]}")
    if len(ok) != 1 or len(rows) != 1:
        print("FAIL：互斥失守（应为恰一路成功且库里恰一条）")
        return 1
    print("PASS：恰一路成功，同批终点只一条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
