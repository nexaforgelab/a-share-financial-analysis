"""PDF 兜底解析内部行表测试。"""

from __future__ import annotations

import pandas as pd

from data.pdf_parser import _rows_to_statements


def test_rows_to_statements_extracts_three_tables() -> None:
    rows = [
        ["资产总计", "1,000"],
        ["负债合计", "400"],
        ["所有者权益合计", "600"],
        ["营业收入", "800"],
        ["营业成本", "320"],
        ["利润总额", "200"],
        ["所得税费用", "50"],
        ["净利润", "150"],
        ["归属于母公司股东的净利润", "150"],
        ["销售商品、提供劳务收到的现金", "900"],
        ["经营活动产生的现金流量净额", "180"],
        ["购建固定资产、无形资产和其他长期资产支付的现金", "30"],
    ]
    parsed = _rows_to_statements(rows, pd.Timestamp("2024-12-31"))
    assert parsed["balance"].iloc[0]["total_assets"] == 1000
    assert parsed["income"].iloc[0]["revenue"] == 800
    assert parsed["cashflow"].iloc[0]["operating_cashflow"] == 180
