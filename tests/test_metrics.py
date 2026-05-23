"""财务指标公式测试。"""

from __future__ import annotations

import pytest

from metrics.ratios import calculate_financial_metrics, safe_div, yoy_growth
from tests.fixtures import sample_merged


def test_safe_div_scalar_and_series_zero() -> None:
    assert safe_div(10, 2) == 5
    assert safe_div(10, 0) != safe_div(10, 0)


def test_calculate_financial_metrics_core_formulas() -> None:
    metrics = calculate_financial_metrics(sample_merged())
    latest = metrics[metrics["period_label"].eq("2024Q3")].iloc[0]
    assert latest["gross_margin"] == pytest.approx(0.60)
    assert latest["net_margin"] == pytest.approx(0.20)
    assert latest["cash_to_profit"] == pytest.approx(1.10)
    assert latest["free_cashflow"] == pytest.approx(184)
    assert latest["eps"] == pytest.approx(2.40)
    assert latest["revenue_yoy"] == pytest.approx(0.20)


def test_yoy_growth_handles_missing_or_zero_base() -> None:
    df = sample_merged()
    values = df["revenue"].copy()
    values.iloc[0] = 0
    growth = yoy_growth(values, df["period_date"])
    assert growth.iloc[-1] != growth.iloc[-1]
