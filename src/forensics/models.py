"""量化预警模型：Beneish M-Score 与 Altman Z-Score。"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from metrics.ratios import safe_div


@dataclass
class ModelScore:
    name: str
    value: float
    interpretation: str
    available: bool


def beneish_m_score(merged: pd.DataFrame) -> ModelScore:
    """计算 Beneish M-Score。

    公式：M = -4.84 + 0.92*DSRI + 0.528*GMI + 0.404*AQI + 0.892*SGI
    + 0.115*DEPI - 0.172*SGAI + 4.679*TATA - 0.327*LVGI。
    值高于 -1.78 通常提示盈余操纵风险升高。
    """

    df = merged.sort_values("period_date", ascending=False).head(2)
    if len(df) < 2:
        return ModelScore("Beneish M-Score", np.nan, "历史不足，无法计算", False)
    cur, prev = df.iloc[0], df.iloc[1]

    dsri = _ratio(_div(cur, "accounts_receivable_total", "revenue"), _div(prev, "accounts_receivable_total", "revenue"))
    gross_cur = _div(cur.get("revenue", np.nan) - cur.get("operating_cost", np.nan), cur.get("revenue", np.nan))
    gross_prev = _div(prev.get("revenue", np.nan) - prev.get("operating_cost", np.nan), prev.get("revenue", np.nan))
    gmi = _ratio(gross_prev, gross_cur)
    aqi_cur = 1 - _div(cur.get("current_assets", np.nan) + cur.get("fixed_assets", np.nan), cur.get("total_assets", np.nan))
    aqi_prev = 1 - _div(prev.get("current_assets", np.nan) + prev.get("fixed_assets", np.nan), prev.get("total_assets", np.nan))
    aqi = _ratio(aqi_cur, aqi_prev)
    sgi = _ratio(cur.get("revenue", np.nan), prev.get("revenue", np.nan))
    dep_cur = _div(cur.get("depreciation_amortization", np.nan), cur.get("depreciation_amortization", np.nan) + cur.get("fixed_assets", np.nan))
    dep_prev = _div(prev.get("depreciation_amortization", np.nan), prev.get("depreciation_amortization", np.nan) + prev.get("fixed_assets", np.nan))
    depi = _ratio(dep_prev, dep_cur)
    sga_cur = _div(cur.get("selling_expense", np.nan) + cur.get("admin_expense", np.nan), cur.get("revenue", np.nan))
    sga_prev = _div(prev.get("selling_expense", np.nan) + prev.get("admin_expense", np.nan), prev.get("revenue", np.nan))
    sgai = _ratio(sga_cur, sga_prev)
    lvgi = _ratio(_div(cur, "total_liabilities", "total_assets"), _div(prev, "total_liabilities", "total_assets"))
    accruals = cur.get("net_profit_attributable", np.nan) - cur.get("operating_cashflow", np.nan)
    tata = _div(accruals, cur.get("total_assets", np.nan))

    inputs = [dsri, gmi, aqi, sgi, depi, sgai, tata, lvgi]
    if any(pd.isna(x) for x in inputs):
        return ModelScore("Beneish M-Score", np.nan, "字段不足，无法可靠计算", False)
    score = -4.84 + 0.92 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * depi - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi
    interpretation = "高于 -1.78，盈余操纵风险升高" if score > -1.78 else "低于 -1.78，模型未提示显著操纵风险"
    return ModelScore("Beneish M-Score", float(score), interpretation, True)


def altman_z_score(merged: pd.DataFrame, valuation: pd.DataFrame) -> ModelScore:
    """计算 Altman Z-Score。

    公式：Z = 1.2*营运资本/总资产 + 1.4*留存收益/总资产 + 3.3*EBIT/总资产
    + 0.6*市值/总负债 + 1.0*营业收入/总资产。
    """

    if merged.empty:
        return ModelScore("Altman Z-Score", np.nan, "缺少财务数据", False)
    row = merged.sort_values("period_date", ascending=False).iloc[0]
    market_cap = np.nan
    if not valuation.empty and "总市值" in valuation.columns:
        market_series = pd.to_numeric(valuation["总市值"], errors="coerce").dropna()
        if not market_series.empty:
            market_cap = market_series.iloc[-1]
    working_capital = row.get("current_assets", np.nan) - row.get("current_liabilities", np.nan)
    ebit = row.get("total_profit", np.nan) + (0 if pd.isna(row.get("interest_expense", np.nan)) else row.get("interest_expense", 0))
    total_assets = row.get("total_assets", np.nan)
    total_liabilities = row.get("total_liabilities", np.nan)
    parts = [
        _div(working_capital, total_assets),
        _div(row.get("unassigned_profit", np.nan), total_assets),
        _div(ebit, total_assets),
        _div(market_cap, total_liabilities),
        _div(row.get("revenue", np.nan), total_assets),
    ]
    if any(pd.isna(x) for x in parts):
        return ModelScore("Altman Z-Score", np.nan, "字段不足，无法可靠计算", False)
    score = 1.2 * parts[0] + 1.4 * parts[1] + 3.3 * parts[2] + 0.6 * parts[3] + 1.0 * parts[4]
    if score < 1.81:
        interpretation = "低于 1.81，财务困境风险较高"
    elif score < 2.99:
        interpretation = "处于 1.81-2.99 灰色区间"
    else:
        interpretation = "高于 2.99，模型视角财务困境风险较低"
    return ModelScore("Altman Z-Score", float(score), interpretation, True)


def _div(a, b=None, c=None) -> float:
    if c is not None and isinstance(a, pd.Series):
        return float(safe_div(a.get(b, np.nan), a.get(c, np.nan)))
    return float(safe_div(a, b))


def _ratio(a: float, b: float) -> float:
    return float(safe_div(a, b))
