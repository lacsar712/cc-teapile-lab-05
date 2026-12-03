# -*- coding: utf-8 -*-
"""测试隔离：每个测试函数一套独立 SQLite，避免红测改态污染共享 .testdata*。"""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# 必须在 import db 之前落环境，否则 db.DATA 会落到容器默认的 /data。
os.environ["TEAPILE_DATA"] = tempfile.mkdtemp(prefix="tp-f05-")

import db as db_mod  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_db(tmp_path, monkeypatch):
    db_mod.DATA = tmp_path
    db_mod.DB_PATH = tmp_path / "teapile.sqlite3"
    db_mod.ensure_db()
    from seed import seed_data

    seed_data()
    yield


@pytest.fixture(autouse=True)
def _fresh_sessions(monkeypatch):
    from auth import SESSIONS

    monkeypatch.setattr("auth.SESSIONS", {})
