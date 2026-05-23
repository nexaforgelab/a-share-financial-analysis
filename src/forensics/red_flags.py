"""盈余质量与财务造假红旗排查。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from forensics.models import ModelScore, altman_z_score, beneish_m_score
from metrics.ratios import yoy_growth


FIELD_LABELS = {
    "accounts_receivable_total": "应收票据及账款",
    "inventory": "存货",
    "revenue": "营业收入",
}


@dataclass
class RedFlag:
    risk: str
    evidence: str
    severity: str
    confidence: str
    need_manual_check: bool


@dataclass
class ForensicResult:
    flags: list[RedFlag]
    m_score: ModelScore
    z_score: ModelScore
    quality_score: float


def scan_red_flags(
    merged: pd.DataFrame,
    metrics: pd.DataFrame,
    valuation: pd.DataFrame,
    peer_percentiles: dict[str, float],
    config: dict[str, Any],
) -> ForensicResult:
    """基于财务指标、趋势、同行定位和量化模型扫描风险。"""

    thresholds = config.get("thresholds", {})
    q = thresholds.get("quality", {})
    rf = thresholds.get("red_flags", {})
    industry_profile = config.get("analysis_context", {}).get("industry_profile", "general")
    flags: list[RedFlag] = []
    df = merged.sort_values("period_date", ascending=False).copy()
    mt = metrics.sort_values("period_date", ascending=False).copy()
    latest = df.iloc[0]
    latest_m = mt.iloc[0]

    cash_to_profit_series = pd.to_numeric(mt.get("cash_to_profit", pd.Series(dtype=float)), errors="coerce").dropna()
    if len(cash_to_profit_series) >= 3 and (cash_to_profit_series.head(3) < q.get("net_cash_to_profit_warn", 1.0)).all():
        severity = "high" if cash_to_profit_series.head(3).mean() < q.get("net_cash_to_profit_severe", 0.6) else "medium"
        flags.append(
            RedFlag(
                "净利润含金量不足",
                f"近 3 期净现比均值 {cash_to_profit_series.head(3).mean():.2f}",
                severity,
                "高",
                True,
            )
        )

    non_rec = latest_m.get("non_recurring_profit_ratio", np.nan)
    if pd.notna(non_rec) and abs(non_rec) > q.get("non_recurring_profit_ratio_warn", 0.25):
        flags.append(RedFlag("非经常性损益占比较高", f"非经常性损益/归母净利润 {non_rec:.2%}", "medium", "中", True))

    gross = pd.to_numeric(mt.get("gross_margin", pd.Series(dtype=float)), errors="coerce").dropna()
    if len(gross) >= 2 and abs(gross.iloc[0] - gross.iloc[1]) > q.get("gross_margin_change_warn", 0.05):
        flags.append(RedFlag("毛利率异常波动", f"毛利率环比变化 {(gross.iloc[0] - gross.iloc[1]):.2%}", "medium", "中", True))

    cash_sales = latest_m.get("cash_received_to_revenue", np.nan)
    if pd.notna(cash_sales) and cash_sales < q.get("cash_received_to_revenue_warn", 0.85):
        flags.append(RedFlag("销售收现偏弱", f"销售收现比 {cash_sales:.2f}", "medium", "中", True))

    _growth_red_flag(
        flags,
        df,
        "accounts_receivable_total",
        "revenue",
        rf.get("receivable_growth_minus_revenue_growth", 0.20),
        rf.get("growth_balance_to_revenue_materiality", 0.05),
        "应收款增速显著高于收入",
    )
    _growth_red_flag(
        flags,
        df,
        "inventory",
        "revenue",
        rf.get("inventory_growth_minus_revenue_growth", 0.20),
        rf.get("growth_balance_to_revenue_materiality", 0.05),
        "存货增速显著高于收入",
    )

    other_receivable_ratio = _safe_ratio(latest.get("other_receivables", np.nan), latest.get("total_assets", np.nan))
    if pd.notna(other_receivable_ratio) and other_receivable_ratio > rf.get("other_receivable_to_assets", 0.05):
        flags.append(RedFlag("其他应收款异常偏高", f"其他应收款/总资产 {other_receivable_ratio:.2%}", "medium", "中", True))

    goodwill_ratio = _safe_ratio(latest.get("goodwill", np.nan), latest.get("total_assets", np.nan))
    if pd.notna(goodwill_ratio) and goodwill_ratio > rf.get("goodwill_to_assets", 0.15):
        flags.append(RedFlag("商誉减值风险", f"商誉/总资产 {goodwill_ratio:.2%}", "medium", "中", True))

    if industry_profile != "bank":
        debt_ratio = _safe_ratio(latest.get("interest_bearing_debt", np.nan), latest.get("total_assets", np.nan))
        cash_ratio = _safe_ratio(latest.get("cash_monetary", np.nan), latest.get("total_assets", np.nan))
        if (
            pd.notna(debt_ratio)
            and pd.notna(cash_ratio)
            and debt_ratio > rf.get("debt_cash_double_high_to_assets", 0.25)
            and cash_ratio > rf.get("debt_cash_double_high_to_assets", 0.25)
        ):
            flags.append(RedFlag("有息负债与货币资金双高", f"有息债务/资产 {debt_ratio:.2%}，货币资金/资产 {cash_ratio:.2%}", "high", "中", True))

        debt_to_ebitda = latest_m.get("interest_bearing_debt_to_ebitda", np.nan)
        if pd.notna(debt_to_ebitda) and debt_to_ebitda > rf.get("high_interest_debt_to_ebitda", 4.0):
            flags.append(RedFlag("债务压力偏高", f"有息负债/EBITDA {debt_to_ebitda:.2f}", "medium", "中", True))

    if peer_percentiles.get("净利率-3年平均", 0.5) > 0.9 and peer_percentiles.get("ROE-3年平均", 0.5) > 0.9:
        flags.append(RedFlag("盈利指标显著高于同行", "净利率和 ROE 均处同行前 10%，需结合商业模式解释", "low", "中", True))

    m_score = beneish_m_score(merged)
    if m_score.available and m_score.value > thresholds.get("models", {}).get("beneish_m_score_warning", -1.78):
        flags.append(RedFlag("Beneish M-Score 预警", f"M-Score {m_score.value:.2f}，{m_score.interpretation}", "high", "中", True))
    if industry_profile == "bank":
        z_score = ModelScore("Altman Z-Score", np.nan, "银行业不适用，应改看资本充足率、不良率和拨备覆盖率", False)
    else:
        z_score = altman_z_score(merged, valuation)
        if z_score.available and z_score.value < thresholds.get("models", {}).get("altman_z_grey", 2.99):
            severity = "high" if z_score.value < thresholds.get("models", {}).get("altman_z_distress", 1.81) else "medium"
            flags.append(RedFlag("Altman Z-Score 偏弱", f"Z-Score {z_score.value:.2f}，{z_score.interpretation}", severity, "中", True))

    quality_score = _quality_score(flags, latest_m)
    return ForensicResult(flags=flags, m_score=m_score, z_score=z_score, quality_score=quality_score)


def _growth_red_flag(
    flags: list[RedFlag],
    df_desc: pd.DataFrame,
    field: str,
    revenue_field: str,
    threshold: float,
    materiality: float,
    risk: str,
) -> None:
    df = df_desc.sort_values("period_date")
    if field not in df.columns or revenue_field not in df.columns:
        return
    growth = yoy_growth(df[field], df["period_date"])
    rev_growth = yoy_growth(df[revenue_field], df["period_date"])
    if growth.empty or rev_growth.empty:
        return
    spread = growth.iloc[-1] - rev_growth.iloc[-1] if len(growth) else np.nan
    latest_growth = growth.iloc[-1] if len(growth) else np.nan
    latest_rev = rev_growth.iloc[-1] if len(rev_growth) else np.nan
    latest_balance_to_revenue = _safe_ratio(df[field].iloc[-1], df[revenue_field].iloc[-1])
    if pd.notna(spread) and spread > threshold and pd.notna(latest_balance_to_revenue) and latest_balance_to_revenue > materiality:
        flags.append(
            RedFlag(
                risk,
                f"{FIELD_LABELS.get(field, field)} 同比 {latest_growth:.2%}，收入同比 {latest_rev:.2%}，余额/收入 {latest_balance_to_revenue:.2%}",
                "high",
                "高",
                True,
            )
        )


def _safe_ratio(a: object, b: object) -> float:
    try:
        if pd.isna(a) or pd.isna(b) or float(b) == 0:
            return np.nan
        return float(a) / float(b)
    except Exception:
        return np.nan


def _quality_score(flags: list[RedFlag], latest_metrics: pd.Series) -> float:
    score = 100.0
    for flag in flags:
        score -= {"high": 18, "medium": 10, "low": 5}.get(flag.severity, 5)
    ctp = latest_metrics.get("cash_to_profit", np.nan)
    roe = latest_metrics.get("roe", np.nan)
    debt = latest_metrics.get("debt_to_asset", np.nan)
    if pd.notna(ctp) and ctp > 1.2:
        score += 5
    if pd.notna(roe) and roe > 0.15:
        score += 5
    if pd.notna(debt) and debt < 0.5:
        score += 5
    if any(flag.severity == "high" for flag in flags):
        score = min(score, 75)
    elif any(flag.severity == "medium" for flag in flags):
        score = min(score, 90)
    elif any(flag.severity == "low" for flag in flags):
        score = min(score, 95)
    return max(0.0, min(100.0, score))
