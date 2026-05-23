"""纵向趋势分析。"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


KEY_TREND_METRICS = [
    "revenue_yoy",
    "net_profit_yoy",
    "gross_margin",
    "roe",
    "debt_to_asset",
    "cash_to_profit",
    "free_cashflow",
]


@dataclass
class TrendAnalysis:
    annual: pd.DataFrame
    quarterly: pd.DataFrame
    comments: list[str] = field(default_factory=list)
    cagr: dict[str, float] = field(default_factory=dict)


def analyze_trends(merged: pd.DataFrame, metrics: pd.DataFrame, annual_years: int = 5, quarters: int = 8) -> TrendAnalysis:
    """提取近 5 年与近 8 季趋势，并识别改善/恶化拐点。"""

    combined = metrics.merge(
        merged[["period_date", "period_label", "revenue", "net_profit_attributable", "operating_cashflow"]],
        on=["period_date", "period_label"],
        how="left",
    )
    combined = combined.sort_values("period_date", ascending=False)
    annual = combined[combined["period_date"].dt.month.eq(12)].head(annual_years).copy()
    quarterly = combined.head(quarters).copy()
    comments = _trend_comments(quarterly)
    cagr = {
        "revenue_cagr": _cagr(annual.sort_values("period_date"), "revenue"),
        "net_profit_cagr": _cagr(annual.sort_values("period_date"), "net_profit_attributable"),
        "operating_cashflow_cagr": _cagr(annual.sort_values("period_date"), "operating_cashflow"),
    }
    return TrendAnalysis(annual=annual, quarterly=quarterly, comments=comments, cagr=cagr)


def _trend_comments(df_desc: pd.DataFrame) -> list[str]:
    comments: list[str] = []
    df = df_desc.sort_values("period_date")
    for col in KEY_TREND_METRICS:
        if col not in df.columns:
            continue
        values = pd.to_numeric(df[col], errors="coerce").dropna()
        if len(values) < 3:
            continue
        recent = values.iloc[-3:]
        direction = "改善" if recent.iloc[-1] > recent.iloc[0] else "恶化"
        if recent.is_monotonic_increasing or recent.is_monotonic_decreasing:
            comments.append(f"{col} 近 3 期连续{direction}")
        change = recent.iloc[-1] - recent.iloc[-2]
        prev_change = recent.iloc[-2] - recent.iloc[-3]
        if change * prev_change < 0:
            comments.append(f"{col} 最近一期出现方向性拐点")
    return comments[:8]


def _cagr(df_asc: pd.DataFrame, col: str) -> float:
    if col not in df_asc.columns or len(df_asc) < 2:
        return np.nan
    values = pd.to_numeric(df_asc[col], errors="coerce").dropna()
    if len(values) < 2:
        return np.nan
    start, end = float(values.iloc[0]), float(values.iloc[-1])
    years = max(len(values) - 1, 1)
    if start <= 0 or end <= 0:
        return np.nan
    return float((end / start) ** (1 / years) - 1)
