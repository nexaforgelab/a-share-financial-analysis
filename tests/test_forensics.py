"""财务红旗扫描测试。"""

from __future__ import annotations

from forensics.red_flags import scan_red_flags
from metrics.ratios import calculate_financial_metrics
from tests.fixtures import sample_merged


def _config() -> dict:
    return {
        "thresholds": {
            "quality": {
                "net_cash_to_profit_warn": 1.0,
                "net_cash_to_profit_severe": 0.6,
                "non_recurring_profit_ratio_warn": 0.25,
                "gross_margin_change_warn": 0.05,
                "cash_received_to_revenue_warn": 0.85,
            },
            "red_flags": {
                "receivable_growth_minus_revenue_growth": 0.20,
                "inventory_growth_minus_revenue_growth": 0.20,
                "growth_balance_to_revenue_materiality": 0.05,
                "other_receivable_to_assets": 0.05,
                "goodwill_to_assets": 0.15,
                "debt_cash_double_high_to_assets": 0.25,
                "high_interest_debt_to_ebitda": 4.0,
            },
            "models": {
                "beneish_m_score_warning": -1.78,
                "altman_z_distress": 1.81,
                "altman_z_grey": 2.99,
            },
        }
    }


def test_red_flags_detect_cash_quality_and_inventory_growth() -> None:
    df = sample_merged()
    df.loc[df["period_label"].isin(["2024Q1", "2024H1", "2024Q3"]), "operating_cashflow"] = [30, 60, 80]
    df.loc[df["period_label"].eq("2024Q3"), "inventory"] = 700
    metrics = calculate_financial_metrics(df)
    result = scan_red_flags(df, metrics, valuation=df[["period_date"]].copy(), peer_percentiles={}, config=_config())
    risks = {flag.risk for flag in result.flags}
    assert "净利润含金量不足" in risks
    assert "存货增速显著高于收入" in risks
    assert result.quality_score <= 75


def test_receivable_growth_ignores_immaterial_balance() -> None:
    df = sample_merged()
    df.loc[df["period_label"].eq("2023Q3"), "accounts_receivable_total"] = 1
    df.loc[df["period_label"].eq("2024Q3"), "accounts_receivable_total"] = 20
    metrics = calculate_financial_metrics(df)
    result = scan_red_flags(df, metrics, valuation=df[["period_date"]].copy(), peer_percentiles={}, config=_config())
    assert "应收款增速显著高于收入" not in {flag.risk for flag in result.flags}
