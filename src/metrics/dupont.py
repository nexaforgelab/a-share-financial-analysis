"""杜邦拆解。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from metrics.ratios import safe_div


def calculate_dupont(merged: pd.DataFrame, metrics: pd.DataFrame) -> pd.DataFrame:
    """计算杜邦三因子与五因子拆解。

    三因子：ROE = 净利率 × 总资产周转率 × 权益乘数。
    五因子：ROE = 税负因子 × 利息负担 × EBIT 利润率 × 总资产周转率 × 权益乘数。
    """

    df = merged.copy().sort_values("period_date").reset_index(drop=True)
    m = metrics.copy().sort_values("period_date").reset_index(drop=True)
    for col in ["total_assets", "total_parent_equity", "total_equity", "net_profit_attributable", "revenue", "total_profit", "income_tax", "interest_expense", "operating_profit"]:
        if col not in df.columns:
            df[col] = np.nan

    avg_assets = (df["total_assets"] + df["total_assets"].shift(1)) / 2
    avg_equity = (df["total_parent_equity"].fillna(df["total_equity"]) + df["total_parent_equity"].fillna(df["total_equity"]).shift(1)) / 2
    ebit = df["total_profit"].fillna(df["operating_profit"]) + df["interest_expense"].fillna(0)

    out = df[["period_date", "period_label"]].copy()
    out["net_margin"] = safe_div(df["net_profit_attributable"], df["revenue"])
    out["asset_turnover"] = safe_div(df["revenue"], avg_assets)
    out["equity_multiplier"] = safe_div(avg_assets, avg_equity)
    out["roe_three_factor"] = out["net_margin"] * out["asset_turnover"] * out["equity_multiplier"]
    out["tax_burden"] = safe_div(df["net_profit_attributable"], df["total_profit"])
    out["interest_burden"] = safe_div(df["total_profit"], ebit)
    out["ebit_margin"] = safe_div(ebit, df["revenue"])
    out["roe_five_factor"] = (
        out["tax_burden"]
        * out["interest_burden"]
        * out["ebit_margin"]
        * out["asset_turnover"]
        * out["equity_multiplier"]
    )
    if "roe" in m.columns:
        out["roe_reported_formula"] = m["roe"].to_numpy()
    return out.sort_values("period_date", ascending=False).reset_index(drop=True)


def latest_dupont_comment(dupont: pd.DataFrame) -> str:
    """生成最近一期杜邦归因的简短文字。"""

    if dupont.empty:
        return "杜邦拆解数据不足。"
    row = dupont.sort_values("period_date", ascending=False).iloc[0]
    parts = {
        "净利率": row.get("net_margin"),
        "总资产周转率": row.get("asset_turnover"),
        "权益乘数": row.get("equity_multiplier"),
    }
    valid = {k: v for k, v in parts.items() if pd.notna(v)}
    if len(valid) < 3:
        return "杜邦拆解字段不完整，无法可靠归因。"
    dominant = max(valid.items(), key=lambda kv: abs(float(kv[1])))
    return (
        f"ROE 主要由{dominant[0]}驱动；"
        f"净利率 {valid['净利率']:.2%}，总资产周转率 {valid['总资产周转率']:.2f}，"
        f"权益乘数 {valid['权益乘数']:.2f}。"
    )
