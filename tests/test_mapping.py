"""科目映射与日期解析测试。"""

from __future__ import annotations

import pandas as pd

from data.mapping import normalize_statement, period_to_report_date, report_date_to_period_label, to_number


def test_period_parse_and_label() -> None:
    assert period_to_report_date("2024Q3") == pd.Timestamp("2024-09-30")
    assert period_to_report_date("2023A") == pd.Timestamp("2023-12-31")
    assert report_date_to_period_label(pd.Timestamp("2024-06-30")) == "2024H1"


def test_to_number_handles_common_cells() -> None:
    assert to_number("1,234.50") == 1234.5
    assert to_number("(123)") == -123.0
    assert pd.isna(to_number("--"))


def test_normalize_statement_maps_chinese_aliases() -> None:
    raw = pd.DataFrame(
        [
            {
                "报告日期": "2024年9月30日",
                "股票简称": "样本",
                "营业收入": "1,000",
                "营业成本": "400",
                "归属于母公司股东的净利润": "200",
            }
        ]
    )
    normalized = normalize_statement(raw, "income", "fixture")
    row = normalized.iloc[0]
    assert row["period_label"] == "2024Q3"
    assert row["company_name"] == "样本"
    assert row["revenue"] == 1000
    assert row["operating_cost"] == 400
    assert row["net_profit_attributable"] == 200
