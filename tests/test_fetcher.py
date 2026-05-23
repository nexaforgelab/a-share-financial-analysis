"""取数辅助函数测试。"""

from __future__ import annotations

import pandas as pd
import pytest

from data.fetcher import latest_dividend_yield, normalize_code


def test_normalize_code_variants() -> None:
    assert normalize_code("600519") == "600519"
    assert normalize_code("SH600519") == "600519"
    assert normalize_code("sz000001") == "000001"
    with pytest.raises(ValueError):
        normalize_code("123")


def test_latest_dividend_yield_uses_trailing_implemented_dividend() -> None:
    valuation = pd.DataFrame([{"数据日期": "2024-12-31", "当日收盘价": 100.0}])
    dividend = pd.DataFrame(
        [
            {"除权除息日": "2024-06-01", "派息": 10.0, "进度": "实施"},
            {"除权除息日": "2023-01-01", "派息": 99.0, "进度": "实施"},
            {"除权除息日": "2024-08-01", "派息": 20.0, "进度": "预案"},
        ]
    )
    assert latest_dividend_yield(dividend, valuation) == pytest.approx(0.01)
