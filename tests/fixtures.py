"""离线财务测试夹具。"""

from __future__ import annotations

import pandas as pd


def sample_merged() -> pd.DataFrame:
    """构造能覆盖指标、勾稽、趋势和红旗的简化三表合并数据。"""

    rows = [
        _row("2023-09-30", "2023Q3", revenue=1000, cost=400, profit=200, cfo=220, assets=2000, liabilities=900, equity=1100, ar=100, inventory=200),
        _row("2024-03-31", "2024Q1", revenue=360, cost=144, profit=72, cfo=80, assets=2100, liabilities=950, equity=1150, ar=110, inventory=210),
        _row("2024-06-30", "2024H1", revenue=760, cost=304, profit=152, cfo=170, assets=2300, liabilities=1050, equity=1250, ar=120, inventory=230),
        _row("2024-09-30", "2024Q3", revenue=1200, cost=480, profit=240, cfo=264, assets=2500, liabilities=1300, equity=1200, ar=130, inventory=260),
    ]
    return pd.DataFrame(rows)


def _row(
    date: str,
    label: str,
    *,
    revenue: float,
    cost: float,
    profit: float,
    cfo: float,
    assets: float,
    liabilities: float,
    equity: float,
    ar: float,
    inventory: float,
) -> dict:
    total_profit = profit / 0.75
    tax = total_profit - profit
    return {
        "period_date": pd.Timestamp(date),
        "period_label": label,
        "company_name": "样本公司",
        "code": "000001",
        "data_sources": "fixture",
        "report_scope": "合并报表",
        "unit": "CNY_yuan",
        "total_assets": assets,
        "total_liabilities": liabilities,
        "total_equity": equity,
        "total_parent_equity": equity,
        "total_liab_equity": assets,
        "current_assets": assets * 0.5,
        "current_liabilities": liabilities * 0.45,
        "cash_monetary": assets * 0.1,
        "accounts_receivable_total": ar,
        "accounts_payable_total": cost * 0.2,
        "inventory": inventory,
        "fixed_assets": assets * 0.25,
        "goodwill": 0,
        "other_receivables": assets * 0.01,
        "interest_bearing_debt": liabilities * 0.2,
        "short_term_borrowing": liabilities * 0.1,
        "long_term_borrowing": liabilities * 0.1,
        "revenue": revenue,
        "operating_cost": cost,
        "selling_expense": revenue * 0.05,
        "admin_expense": revenue * 0.04,
        "rd_expense": revenue * 0.03,
        "interest_expense": max(liabilities * 0.005, 1),
        "operating_profit": total_profit,
        "total_profit": total_profit,
        "income_tax": tax,
        "net_profit": profit,
        "net_profit_attributable": profit,
        "non_gaap_net_profit": profit * 0.95,
        "minority_interest": 0,
        "cash_received_sales": revenue * 1.05,
        "operating_cashflow": cfo,
        "investing_cashflow": -80,
        "financing_cashflow": -60,
        "capex": 80,
        "cash_net_increase": 20,
        "begin_cash_equivalents": 100,
        "end_cash_equivalents": 120,
        "depreciation_amortization": 30,
        "share_capital": 100,
        "unassigned_profit": equity * 0.4,
    }
