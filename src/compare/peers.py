"""同行匹配与横向对比。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from data.fetcher import FinancialDataFetcher, em_symbol, normalize_code


@dataclass
class PeerComparison:
    peer_codes: list[str]
    valuation: pd.DataFrame = field(default_factory=pd.DataFrame)
    dupont: pd.DataFrame = field(default_factory=pd.DataFrame)
    growth: pd.DataFrame = field(default_factory=pd.DataFrame)
    scale: pd.DataFrame = field(default_factory=pd.DataFrame)
    percentiles: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class PeerAnalyzer:
    """用 Eastmoney 同行比较接口自动找可比公司，并计算行业定位。"""

    def __init__(self, config: dict[str, Any], fetcher: FinancialDataFetcher) -> None:
        self.config = config
        self.fetcher = fetcher

    def analyze(self, code: str, manual_peers: list[str] | None = None) -> PeerComparison:
        """返回同行列表、比较表和关键指标分位。"""

        warnings: list[str] = []
        peers = self.discover_peers(code, manual_peers, warnings)
        valuation = self._call_peer_endpoint("stock_zh_valuation_comparison_em", code, warnings)
        dupont = self._call_peer_endpoint("stock_zh_dupont_comparison_em", code, warnings)
        growth = self._call_peer_endpoint("stock_zh_growth_comparison_em", code, warnings)
        scale = self._call_peer_endpoint("stock_zh_scale_comparison_em", code, warnings)

        percentiles = {}
        percentiles.update(_percentiles_from_table(dupont, code, {"ROE-3年平均": True, "净利率-3年平均": True, "总资产周转率-3年平均": True}))
        percentiles.update(_percentiles_from_table(valuation, code, {"市盈率-TTM": False, "市净率-MRQ": False, "市销率-TTM": False, "PEG": False}))
        percentiles.update(_percentiles_from_table(growth, code, {"营业收入增长率-3年复合": True, "净利润增长率-3年复合": True}))

        return PeerComparison(
            peer_codes=peers,
            valuation=_filter_rows(valuation, code, peers),
            dupont=_filter_rows(dupont, code, peers),
            growth=_filter_rows(growth, code, peers),
            scale=_filter_rows(scale, code, peers),
            percentiles=percentiles,
            warnings=warnings,
        )

    def discover_peers(self, code: str, manual_peers: list[str] | None, warnings: list[str]) -> list[str]:
        """自动匹配同行；手填 peers 优先。"""

        if manual_peers:
            return [normalize_code(x) for x in manual_peers if normalize_code(x) != normalize_code(code)]
        configured = self.config.get("peers", {}).get("manual", [])
        if configured:
            return [normalize_code(x) for x in configured if normalize_code(x) != normalize_code(code)]

        count = int(self.config.get("analysis", {}).get("peer_count", 5))
        for func_name in ("stock_zh_dupont_comparison_em", "stock_zh_valuation_comparison_em", "stock_zh_growth_comparison_em"):
            table = self._call_peer_endpoint(func_name, code, warnings)
            if table.empty or "代码" not in table.columns:
                continue
            peers = [
                normalize_code(str(x), allow_short=True)
                for x in table["代码"].dropna().astype(str)
                if str(x).isdigit() and normalize_code(str(x), allow_short=True) != normalize_code(code)
            ]
            if peers:
                return peers[:count]
        warnings.append("无法自动匹配同行；横向比较仅展示本公司可用指标")
        return []

    def _call_peer_endpoint(self, func_name: str, code: str, warnings: list[str]) -> pd.DataFrame:
        try:
            return self.fetcher._cached_call(func_name, {"symbol": em_symbol(code)})
        except Exception as exc:
            warnings.append(f"{func_name} 获取失败: {exc}")
            return pd.DataFrame()


def _filter_rows(df: pd.DataFrame, code: str, peers: list[str]) -> pd.DataFrame:
    if df.empty or "代码" not in df.columns:
        return df
    keep = {normalize_code(code), *peers, "行业中值", "行业平均"}
    mask = df["代码"].astype(str).map(lambda x: x in keep or normalize_code(x, allow_short=True) in keep if x.isdigit() else x in keep)
    return df[mask].reset_index(drop=True)


def _percentiles_from_table(df: pd.DataFrame, code: str, metrics: dict[str, bool]) -> dict[str, float]:
    if df.empty or "代码" not in df.columns:
        return {}
    peers = df[df["代码"].astype(str).str.isdigit()].copy()
    target = peers[peers["代码"].astype(str).map(lambda x: normalize_code(x, allow_short=True)) == normalize_code(code)]
    if target.empty:
        return {}
    out = {}
    for col, higher_is_better in metrics.items():
        if col not in peers.columns:
            continue
        values = pd.to_numeric(peers[col], errors="coerce").dropna()
        target_value = pd.to_numeric(target[col], errors="coerce").dropna()
        if values.empty or target_value.empty:
            continue
        tv = float(target_value.iloc[0])
        if higher_is_better:
            pct = float((values <= tv).mean())
        else:
            pct = float((values >= tv).mean())
        if not np.isnan(pct):
            out[col] = pct
    return out
