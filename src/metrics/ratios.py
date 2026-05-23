"""财务指标公式集中管理。

本模块只做确定性数值计算；所有公式都在函数 docstring 中声明口径。
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np
import pandas as pd


def safe_div(numerator: float | pd.Series, denominator: float | pd.Series) -> float | pd.Series:
    """安全除法：分母为 0 或缺失时返回 NaN。"""

    if not isinstance(numerator, pd.Series) and not isinstance(denominator, pd.Series):
        try:
            if pd.isna(numerator) or pd.isna(denominator) or float(denominator) == 0:
                return np.nan
            return float(numerator) / float(denominator)
        except Exception:
            return np.nan
    with np.errstate(divide="ignore", invalid="ignore"):
        result = numerator / denominator
    if isinstance(result, pd.Series):
        return result.replace([np.inf, -np.inf], np.nan)
    if result in (np.inf, -np.inf) or (isinstance(result, float) and math.isnan(result)):
        return np.nan
    return result


def gross_margin(revenue: pd.Series, operating_cost: pd.Series) -> pd.Series:
    """毛利率 = (营业收入 - 营业成本) / 营业收入。"""

    return safe_div(revenue - operating_cost, revenue)


def net_margin(net_profit_attributable: pd.Series, revenue: pd.Series) -> pd.Series:
    """净利率 = 归属于母公司股东的净利润 / 营业收入。"""

    return safe_div(net_profit_attributable, revenue)


def roe(net_profit_attributable: pd.Series, avg_parent_equity: pd.Series) -> pd.Series:
    """ROE = 归母净利润 / 平均归母权益。"""

    return safe_div(net_profit_attributable, avg_parent_equity)


def roa(net_profit: pd.Series, avg_total_assets: pd.Series) -> pd.Series:
    """ROA = 净利润 / 平均总资产。"""

    return safe_div(net_profit, avg_total_assets)


def roic(ebit: pd.Series, income_tax: pd.Series, total_profit: pd.Series, avg_invested_capital: pd.Series) -> pd.Series:
    """ROIC = NOPAT / 平均投入资本；NOPAT = EBIT * (1 - 所得税费用 / 利润总额)。"""

    tax_rate = safe_div(income_tax, total_profit).clip(lower=0, upper=0.8)
    nopat = ebit * (1 - tax_rate.fillna(0.25))
    return safe_div(nopat, avg_invested_capital)


def receivable_turnover_days(avg_receivables: pd.Series, revenue: pd.Series, days: pd.Series) -> pd.Series:
    """应收账款周转天数 = 平均应收票据及账款 / 营业收入 * 报告期天数。"""

    return safe_div(avg_receivables, revenue) * days


def inventory_turnover_days(avg_inventory: pd.Series, operating_cost: pd.Series, days: pd.Series) -> pd.Series:
    """存货周转天数 = 平均存货 / 营业成本 * 报告期天数。"""

    return safe_div(avg_inventory, operating_cost) * days


def payable_turnover_days(avg_payables: pd.Series, operating_cost: pd.Series, days: pd.Series) -> pd.Series:
    """应付账款周转天数 = 平均应付票据及账款 / 营业成本 * 报告期天数。"""

    return safe_div(avg_payables, operating_cost) * days


def cash_conversion_cycle(dso: pd.Series, dio: pd.Series, dpo: pd.Series) -> pd.Series:
    """现金转换周期 = 应收周转天数 + 存货周转天数 - 应付周转天数。"""

    return dso + dio - dpo


def total_asset_turnover(revenue: pd.Series, avg_total_assets: pd.Series) -> pd.Series:
    """总资产周转率 = 营业收入 / 平均总资产。"""

    return safe_div(revenue, avg_total_assets)


def debt_to_asset(total_liabilities: pd.Series, total_assets: pd.Series) -> pd.Series:
    """资产负债率 = 负债合计 / 资产总计。"""

    return safe_div(total_liabilities, total_assets)


def current_ratio(current_assets: pd.Series, current_liabilities: pd.Series) -> pd.Series:
    """流动比率 = 流动资产 / 流动负债。"""

    return safe_div(current_assets, current_liabilities)


def quick_ratio(current_assets: pd.Series, inventory: pd.Series, current_liabilities: pd.Series) -> pd.Series:
    """速动比率 = (流动资产 - 存货) / 流动负债。"""

    return safe_div(current_assets - inventory.fillna(0), current_liabilities)


def interest_coverage(ebit: pd.Series, interest_expense: pd.Series) -> pd.Series:
    """利息保障倍数 = EBIT / 利息费用。"""

    return safe_div(ebit, interest_expense.abs())


def interest_debt_to_ebitda(interest_bearing_debt: pd.Series, ebitda: pd.Series) -> pd.Series:
    """有息负债/EBITDA = 有息债务 / EBITDA。"""

    return safe_div(interest_bearing_debt, ebitda)


def yoy_growth(values: pd.Series, dates: pd.Series) -> pd.Series:
    """同比增速 = 本期值 / 去年同报告日值 - 1。"""

    df = pd.DataFrame({"date": dates, "value": values}).copy()
    df["year"] = df["date"].dt.year
    df["month"] = df["date"].dt.month
    df["day"] = df["date"].dt.day
    lookup = {(r.year, r.month, r.day): r.value for r in df.itertuples(index=False)}
    out = []
    for row in df.itertuples(index=False):
        prev = lookup.get((row.year - 1, row.month, row.day), np.nan)
        if pd.isna(row.value) or pd.isna(prev) or prev == 0:
            out.append(np.nan)
        else:
            out.append(safe_div(row.value - prev, abs(prev)))
    return pd.Series(out, index=values.index, dtype="float64")


def cash_to_profit(operating_cashflow: pd.Series, net_profit_attributable: pd.Series) -> pd.Series:
    """净现比 = 经营活动现金流量净额 / 归母净利润。"""

    return safe_div(operating_cashflow, net_profit_attributable)


def free_cash_flow(operating_cashflow: pd.Series, capex: pd.Series) -> pd.Series:
    """自由现金流 FCF = 经营活动现金流量净额 - 购建长期资产支付的现金。"""

    return operating_cashflow - capex.fillna(0)


def cash_received_to_revenue(cash_received_sales: pd.Series, revenue: pd.Series) -> pd.Series:
    """销售收现比 = 销售商品、提供劳务收到的现金 / 营业收入。"""

    return safe_div(cash_received_sales, revenue)


def eps(net_profit_attributable: pd.Series, shares: pd.Series) -> pd.Series:
    """EPS = 归母净利润 / 总股本。"""

    return safe_div(net_profit_attributable, shares)


def operating_cashflow_per_share(operating_cashflow: pd.Series, shares: pd.Series) -> pd.Series:
    """每股经营现金流 = 经营活动现金流量净额 / 总股本。"""

    return safe_div(operating_cashflow, shares)


def book_value_per_share(parent_equity: pd.Series, shares: pd.Series) -> pd.Series:
    """每股净资产 = 归母权益 / 总股本。"""

    return safe_div(parent_equity, shares)


def calculate_financial_metrics(merged: pd.DataFrame) -> pd.DataFrame:
    """批量计算财务指标，返回按报告日倒序排列的 DataFrame。"""

    df = merged.copy().sort_values("period_date").reset_index(drop=True)
    ensure_columns(
        df,
        [
            "revenue",
            "operating_cost",
            "net_profit",
            "net_profit_attributable",
            "non_gaap_net_profit",
            "total_assets",
            "total_parent_equity",
            "total_equity",
            "total_liabilities",
            "current_assets",
            "current_liabilities",
            "inventory",
            "accounts_receivable_total",
            "accounts_payable_total",
            "interest_expense",
            "total_profit",
            "income_tax",
            "operating_profit",
            "interest_bearing_debt",
            "cash_monetary",
            "depreciation_amortization",
            "operating_cashflow",
            "cash_received_sales",
            "capex",
            "share_capital",
            "goodwill",
            "other_receivables",
            "selling_expense",
            "admin_expense",
            "rd_expense",
            "unassigned_profit",
            "fixed_assets",
        ],
    )

    metrics = df[["period_date", "period_label"]].copy()
    metrics["days_in_period"] = df["period_date"].map(_days_in_period)
    avg_assets = _average(df["total_assets"])
    avg_parent_equity = _average(df["total_parent_equity"].fillna(df["total_equity"]))
    avg_receivables = _average(df["accounts_receivable_total"])
    avg_inventory = _average(df["inventory"])
    avg_payables = _average(df["accounts_payable_total"])
    invested_capital = df["total_equity"].fillna(0) + df["interest_bearing_debt"].fillna(0) - df["cash_monetary"].fillna(0)
    avg_invested_capital = _average(invested_capital)
    ebit = df["total_profit"].fillna(df["operating_profit"]) + df["interest_expense"].fillna(0)
    ebitda = ebit + df["depreciation_amortization"].fillna(0)
    shares = df["share_capital"].replace(0, np.nan)

    metrics["gross_margin"] = gross_margin(df["revenue"], df["operating_cost"])
    metrics["net_margin"] = net_margin(df["net_profit_attributable"], df["revenue"])
    metrics["roe"] = roe(df["net_profit_attributable"], avg_parent_equity)
    metrics["roa"] = roa(df["net_profit"], avg_assets)
    metrics["roic"] = roic(ebit, df["income_tax"], df["total_profit"], avg_invested_capital)
    metrics["receivable_turnover_days"] = receivable_turnover_days(avg_receivables, df["revenue"], metrics["days_in_period"])
    metrics["inventory_turnover_days"] = inventory_turnover_days(avg_inventory, df["operating_cost"], metrics["days_in_period"])
    metrics["payable_turnover_days"] = payable_turnover_days(avg_payables, df["operating_cost"], metrics["days_in_period"])
    metrics["cash_conversion_cycle"] = cash_conversion_cycle(
        metrics["receivable_turnover_days"], metrics["inventory_turnover_days"], metrics["payable_turnover_days"]
    )
    metrics["total_asset_turnover"] = total_asset_turnover(df["revenue"], avg_assets)
    metrics["debt_to_asset"] = debt_to_asset(df["total_liabilities"], df["total_assets"])
    metrics["current_ratio"] = current_ratio(df["current_assets"], df["current_liabilities"])
    metrics["quick_ratio"] = quick_ratio(df["current_assets"], df["inventory"], df["current_liabilities"])
    metrics["interest_coverage"] = interest_coverage(ebit, df["interest_expense"])
    metrics["interest_bearing_debt_to_ebitda"] = interest_debt_to_ebitda(df["interest_bearing_debt"], ebitda)
    metrics["revenue_yoy"] = yoy_growth(df["revenue"], df["period_date"])
    metrics["net_profit_yoy"] = yoy_growth(df["net_profit_attributable"], df["period_date"])
    metrics["non_gaap_net_profit_yoy"] = yoy_growth(df["non_gaap_net_profit"], df["period_date"])
    metrics["operating_cashflow_yoy"] = yoy_growth(df["operating_cashflow"], df["period_date"])
    metrics["cash_to_profit"] = cash_to_profit(df["operating_cashflow"], df["net_profit_attributable"])
    metrics["free_cashflow"] = free_cash_flow(df["operating_cashflow"], df["capex"])
    metrics["cash_received_to_revenue"] = cash_received_to_revenue(df["cash_received_sales"], df["revenue"])
    metrics["eps"] = eps(df["net_profit_attributable"], shares)
    metrics["operating_cashflow_per_share"] = operating_cashflow_per_share(df["operating_cashflow"], shares)
    metrics["book_value_per_share"] = book_value_per_share(df["total_parent_equity"], shares)
    metrics["ebit"] = ebit
    metrics["ebitda"] = ebitda
    metrics["invested_capital"] = invested_capital
    metrics["non_recurring_profit_ratio"] = safe_div(
        df["net_profit_attributable"] - df["non_gaap_net_profit"], df["net_profit_attributable"]
    )

    return metrics.sort_values("period_date", ascending=False).reset_index(drop=True)


def ensure_columns(df: pd.DataFrame, columns: Iterable[str]) -> None:
    for col in columns:
        if col not in df.columns:
            df[col] = np.nan


def _average(series: pd.Series) -> pd.Series:
    prev = series.shift(1)
    return (series + prev) / 2


def _days_in_period(date: pd.Timestamp) -> int:
    if pd.isna(date):
        return 365
    month = int(date.month)
    if month <= 3:
        return 90
    if month <= 6:
        return 181
    if month <= 9:
        return 273
    return 365
