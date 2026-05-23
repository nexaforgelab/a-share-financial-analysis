"""机构级财报分析报告生成。"""

from __future__ import annotations

import os
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from compare.peers import PeerComparison
from compare.trend import TrendAnalysis
from data.fetcher import CompanyBundle, latest_dividend_yield
from forensics.red_flags import ForensicResult
from metrics.dupont import latest_dupont_comment
from validate.reconcile import ReconcileResult


class ReportBuilder:
    """把结构化事实整合为 Markdown 报告。"""

    def __init__(self, config: dict[str, Any], root: Path, output_dir: Path | None = None) -> None:
        self.config = config
        self.root = root
        self.report_dir = output_dir if output_dir is not None else root / "data" / "reports"
        self.report_dir.mkdir(parents=True, exist_ok=True)

    def build(
        self,
        bundle: CompanyBundle,
        metrics: pd.DataFrame,
        dupont: pd.DataFrame,
        reconcile: ReconcileResult,
        peer: PeerComparison,
        trend: TrendAnalysis,
        forensic: ForensicResult,
        target_date: pd.Timestamp | None = None,
        use_llm: bool = False,
    ) -> str:
        """生成 Markdown 报告文本。"""

        merged = bundle.merged.sort_values("period_date", ascending=False)
        target_row = _select_row(merged, target_date)
        company = str(bundle.company_info.get("股票简称") or target_row.get("company_name") or bundle.code)
        period = str(target_row.get("period_label", bundle.period or "latest"))
        industry_profile = str(bundle.company_info.get("industry_profile", "general"))
        valuation_snapshot = self._valuation_snapshot(bundle, peer)
        tldr = self._deterministic_judgement(forensic, metrics, peer, valuation_snapshot)
        if use_llm and self.config.get("llm", {}).get("enabled", False):
            tldr = self._llm_judgement(tldr)

        parts = [
            f"# 财报分析报告 | {company}({bundle.code}) | {period}",
            "",
            "## 0. 数据来源与口径",
            f"来源：{target_row.get('data_sources', '结构化数据源')} | 报表口径：{target_row.get('report_scope', '合并报表')} | 单位：人民币元 | 勾稽校验：{'通过' if reconcile.passed else '异常'}({reconcile.summary()})",
            _industry_note(industry_profile),
            _warnings_block(bundle.warnings + peer.warnings),
            "",
            "## 1. 结论速览 TL;DR",
            f"- 财务健康度评分：{forensic.quality_score:.0f}/100",
            f"- 核心优势：{tldr['strength']}",
            f"- 核心风险：{tldr['risk']}",
            f"- 红旗预警数：{len(forensic.flags)} 条（其中高严重度 {sum(1 for f in forensic.flags if f.severity == 'high')} 条）",
            "",
            "## 2. 盈利能力（含杜邦拆解）",
            self._profitability_table(metrics, peer, target_row["period_date"], industry_profile),
            f"**杜邦拆解**：ROE = 净利率 × 总资产周转率 × 权益乘数 → {latest_dupont_comment(dupont)}",
            "",
            "## 3. 营运 / 偿债 / 成长 / 现金流",
            self._operating_table(metrics, target_row["period_date"], industry_profile),
            "",
            "## 4. 横向对比（同行排位）",
            self._peer_tables(peer),
            "",
            "## 5. 纵向趋势（近5年/近8季）",
            self._trend_tables(trend),
            "",
            "## 6. 盈余质量 & 财务红旗",
            self._red_flag_table(forensic),
            f"M-Score: {_score_text(forensic.m_score)}  Z-Score: {_score_text(forensic.z_score)}",
            "",
            "## 7. 估值速览",
            valuation_snapshot.to_markdown(index=False),
            f"**估值判断**：{tldr['valuation']}",
            "",
            "## 8. 综合研判",
            self._comprehensive_judgement(tldr, reconcile, forensic),
            "",
            "---",
            "*本报告由 a-share-financial-analysis 自动生成，财务数据以公司正式披露为准，仅供研究参考，不构成投资建议。*",
            "",
        ]
        return "\n".join(part for part in parts if part is not None)

    def save(self, code: str, period: str, markdown: str) -> Path:
        """保存 Markdown 报告。"""

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.report_dir / f"financial_analysis_{code}_{period}_{ts}.md"
        path.write_text(markdown, encoding="utf-8")
        return path

    def save_json(self, code: str, period: str, summary: dict[str, Any]) -> Path:
        """保存机器可读 JSON 摘要。"""

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.report_dir / f"financial_analysis_{code}_{period}_{ts}.json"
        path.write_text(json.dumps(_jsonable(summary), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def build_summary(
        self,
        bundle: CompanyBundle,
        metrics: pd.DataFrame,
        dupont: pd.DataFrame,
        reconcile: ReconcileResult,
        peer: PeerComparison,
        trend: TrendAnalysis,
        forensic: ForensicResult,
        target_date: pd.Timestamp | None = None,
        run_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """生成机器可读摘要，供自动化验证、看板或下游系统消费。"""

        merged = bundle.merged.sort_values("period_date", ascending=False)
        target_row = _select_row(merged, target_date)
        target_metrics = _select_row(metrics, target_row["period_date"])
        valuation_snapshot = self._valuation_snapshot(bundle, peer)
        latest_valuation_date = _latest_valuation_date(bundle.valuation)
        key_metrics = {
            key: _to_float(target_metrics.get(key, np.nan))
            for key in [
                "gross_margin",
                "net_margin",
                "roe",
                "roa",
                "roic",
                "debt_to_asset",
                "cash_to_profit",
                "free_cashflow",
                "revenue_yoy",
                "net_profit_yoy",
            ]
        }
        return {
            "skill_id": self.config.get("skill", {}).get("id", "a-share-financial-analysis"),
            "company": {
                "code": bundle.code,
                "name": str(bundle.company_info.get("股票简称") or target_row.get("company_name") or bundle.code),
                "market_code": bundle.market_code,
            },
            "period": {
                "requested": bundle.period,
                "actual_label": target_row.get("period_label"),
                "actual_date": target_row.get("period_date"),
            },
            "data": {
                "sources": target_row.get("data_sources"),
                "report_scope": target_row.get("report_scope"),
                "unit": target_row.get("unit"),
                "warnings": list(dict.fromkeys(bundle.warnings + peer.warnings)),
                "errors": bundle.errors,
            },
            "reconcile": {
                "passed": reconcile.passed,
                "summary": reconcile.summary(),
                "issues": [asdict(issue) for issue in reconcile.issues],
            },
            "metrics": key_metrics,
            "dupont": _row_to_dict(_select_row(dupont, target_row["period_date"]) if not dupont.empty else pd.Series(dtype=object)),
            "peer": {
                "peer_codes": peer.peer_codes,
                "percentiles": peer.percentiles,
            },
            "trend": {
                "comments": trend.comments,
                "cagr": trend.cagr,
                "annual_periods": trend.annual.get("period_label", pd.Series(dtype=object)).tolist(),
                "quarterly_periods": trend.quarterly.get("period_label", pd.Series(dtype=object)).tolist(),
            },
            "forensics": {
                "quality_score": forensic.quality_score,
                "red_flag_count": len(forensic.flags),
                "high_red_flag_count": sum(1 for flag in forensic.flags if flag.severity == "high"),
                "flags": [asdict(flag) for flag in forensic.flags],
                "m_score": asdict(forensic.m_score),
                "z_score": asdict(forensic.z_score),
            },
            "valuation": {
                "valuation_date": latest_valuation_date,
                "snapshot": valuation_snapshot.to_dict(orient="records"),
            },
            "run": run_meta or {},
        }

    def _profitability_table(self, metrics: pd.DataFrame, peer: PeerComparison, target_date: pd.Timestamp, industry_profile: str = "general") -> str:
        if industry_profile == "bank":
            items = {
                "净利率": "net_margin",
                "ROE": "roe",
                "ROA": "roa",
                "总资产周转率": "total_asset_turnover",
            }
        else:
            items = {
                "毛利率": "gross_margin",
                "净利率": "net_margin",
                "ROE": "roe",
                "ROA": "roa",
                "ROIC": "roic",
            }
        return _metric_table(metrics, items, target_date, peer.percentiles)

    def _operating_table(self, metrics: pd.DataFrame, target_date: pd.Timestamp, industry_profile: str = "general") -> str:
        if industry_profile == "bank":
            items = {
                "资产负债率": "debt_to_asset",
                "营收同比": "revenue_yoy",
                "归母净利同比": "net_profit_yoy",
                "扣非净利同比": "non_gaap_net_profit_yoy",
                "经营现金流同比": "operating_cashflow_yoy",
                "净现比": "cash_to_profit",
                "FCF": "free_cashflow",
                "EPS": "eps",
                "每股经营现金流": "operating_cashflow_per_share",
                "每股净资产": "book_value_per_share",
            }
        else:
            items = {
                "应收周转天数": "receivable_turnover_days",
                "存货周转天数": "inventory_turnover_days",
                "应付周转天数": "payable_turnover_days",
                "现金转换周期": "cash_conversion_cycle",
                "总资产周转率": "total_asset_turnover",
                "资产负债率": "debt_to_asset",
                "流动比率": "current_ratio",
                "速动比率": "quick_ratio",
                "利息保障倍数": "interest_coverage",
                "有息负债/EBITDA": "interest_bearing_debt_to_ebitda",
                "营收同比": "revenue_yoy",
                "归母净利同比": "net_profit_yoy",
                "扣非净利同比": "non_gaap_net_profit_yoy",
                "经营现金流同比": "operating_cashflow_yoy",
                "净现比": "cash_to_profit",
                "FCF": "free_cashflow",
                "销售收现比": "cash_received_to_revenue",
                "EPS": "eps",
                "每股经营现金流": "operating_cashflow_per_share",
                "每股净资产": "book_value_per_share",
            }
        return _metric_table(metrics, items, target_date, {})

    def _peer_tables(self, peer: PeerComparison) -> str:
        pieces: list[str] = []
        for name, table, cols in [
            ("估值比较", peer.valuation, ["代码", "简称", "市盈率-TTM", "市净率-MRQ", "市销率-TTM", "PEG"]),
            ("杜邦比较", peer.dupont, ["代码", "简称", "ROE-3年平均", "净利率-3年平均", "总资产周转率-3年平均", "权益乘数-3年平均"]),
            ("成长比较", peer.growth, ["代码", "简称", "营业收入增长率-3年复合", "净利润增长率-3年复合"]),
        ]:
            if table.empty:
                continue
            keep = [col for col in cols if col in table.columns]
            if keep:
                pieces.append(f"**{name}**\n\n{table[keep].head(8).to_markdown(index=False)}")
        if not pieces:
            return "同行接口无可用数据。"
        pct = "；".join(f"{k} 分位 {v:.0%}" for k, v in peer.percentiles.items())
        return "\n\n".join(pieces) + (f"\n\n行业定位：{pct}" if pct else "")

    def _trend_tables(self, trend: TrendAnalysis) -> str:
        cols = ["period_label", "gross_margin", "roe", "revenue_yoy", "net_profit_yoy", "cash_to_profit", "free_cashflow"]
        annual = _compact_table(trend.annual, cols)
        quarterly = _compact_table(trend.quarterly, cols)
        cagr = "；".join(f"{k}={_fmt_pct(v)}" for k, v in trend.cagr.items())
        comments = "；".join(trend.comments) if trend.comments else "未识别出连续性强的趋势拐点。"
        return f"**近5年年度趋势**\n\n{annual}\n\n**近8期趋势**\n\n{quarterly}\n\nCAGR：{cagr}\n\n趋势点评：{comments}"

    def _red_flag_table(self, forensic: ForensicResult) -> str:
        if not forensic.flags:
            return "未命中高置信度财务红旗；仍需结合审计意见、附注和公告人工复核。"
        df = pd.DataFrame([asdict(flag) for flag in forensic.flags])
        df = df.rename(
            columns={
                "risk": "风险点",
                "evidence": "证据指标",
                "severity": "严重度",
                "confidence": "置信度",
                "need_manual_check": "是否需人工核实",
            }
        )
        return df.to_markdown(index=False)

    def _valuation_snapshot(self, bundle: CompanyBundle, peer: PeerComparison) -> pd.DataFrame:
        valuation = bundle.valuation.copy()
        rows: list[dict[str, str]] = []
        latest = valuation.tail(1).iloc[0] if not valuation.empty else pd.Series(dtype=object)
        valuation_date = _latest_valuation_date(valuation)
        mappings = {
            "PE(TTM)": "PE(TTM)",
            "PB": "市净率",
            "PS": "市销率",
            "PEG": "PEG值",
        }
        peer_median = _peer_median_row(peer.valuation)
        for label, col in mappings.items():
            value = _to_float(latest.get(col, np.nan))
            percentile = _history_percentile(valuation, col, value)
            peer_value = _peer_value(peer_median, label)
            rows.append(
                {
                    "指标": label,
                    "估值日期": valuation_date or "信息不足",
                    "当前值": _fmt_num(value),
                    "近5年分位": _fmt_pct(percentile),
                    "同行中位": _fmt_num(peer_value),
                    "定位": _valuation_position(percentile),
                }
            )
        div_yield = latest_dividend_yield(bundle.dividend, valuation)
        rows.append({"指标": "股息率", "估值日期": valuation_date or "信息不足", "当前值": _fmt_pct(div_yield), "近5年分位": "信息不足", "同行中位": "信息不足", "定位": _dividend_position(div_yield)})
        return pd.DataFrame(rows)

    def _deterministic_judgement(
        self,
        forensic: ForensicResult,
        metrics: pd.DataFrame,
        peer: PeerComparison,
        valuation_snapshot: pd.DataFrame,
    ) -> dict[str, str]:
        latest = metrics.sort_values("period_date", ascending=False).iloc[0]
        strengths = []
        risks = []
        if latest.get("roe", np.nan) > 0.15:
            strengths.append(f"ROE {_fmt_pct(latest.get('roe'))}，资本回报较强")
        if latest.get("cash_to_profit", np.nan) > 1:
            strengths.append(f"净现比 {latest.get('cash_to_profit'):.2f}，利润现金含量较好")
        if latest.get("debt_to_asset", np.nan) < 0.5:
            strengths.append(f"资产负债率 {_fmt_pct(latest.get('debt_to_asset'))}，杠杆相对克制")
        high_flags = [f for f in forensic.flags if f.severity == "high"]
        if high_flags:
            risks.append("；".join(f.risk for f in high_flags[:3]))
        if latest.get("cash_to_profit", np.nan) < 1:
            risks.append("经营现金流对利润覆盖不足")
        pe_row = valuation_snapshot[valuation_snapshot["指标"].eq("PE(TTM)")]
        valuation = "估值分位信息不足，需结合最新行情和同行估值复核。"
        if not pe_row.empty:
            valuation = f"PE(TTM) 当前处于{pe_row.iloc[0]['近5年分位']}，同行中位 {pe_row.iloc[0]['同行中位']}；需与盈利质量和增速匹配判断。"
        return {
            "strength": "；".join(strengths) if strengths else "未见足够强的量化优势，需结合业务与行业景气度复核",
            "risk": "；".join(risks) if risks else "主要风险未在三表量化扫描中显著暴露，但附注和审计意见仍需人工复核",
            "valuation": valuation,
        }

    def _llm_judgement(self, fallback: dict[str, str]) -> dict[str, str]:
        llm_cfg = self.config.get("llm", {})
        api_key = os.getenv(str(llm_cfg.get("api_key_env", "OPENAI_API_KEY")))
        if not api_key:
            return fallback
        try:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, base_url=llm_cfg.get("base_url"))
            prompt_path = self.root / "src" / "report" / "prompts" / "analyst_prompt.md"
            system = prompt_path.read_text(encoding="utf-8")
            content = "请基于以下初步结论润色为 strength/risk/valuation 三段，不要新增数字：" + str(fallback)
            resp = client.chat.completions.create(
                model=llm_cfg.get("model", "gpt-4.1"),
                temperature=float(llm_cfg.get("temperature", 0.2)),
                messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
                timeout=float(llm_cfg.get("timeout_seconds", 60)),
            )
            text = resp.choices[0].message.content or ""
            if text:
                fallback["risk"] = text.strip()
        except Exception:
            return fallback
        return fallback

    def _comprehensive_judgement(
        self, tldr: dict[str, str], reconcile: ReconcileResult, forensic: ForensicResult
    ) -> str:
        if not reconcile.passed:
            return "存在关键勾稽异常，当前报告只能作为问题定位材料，不宜据此直接形成投资结论。"
        if forensic.quality_score >= 80 and not any(f.severity == "high" for f in forensic.flags):
            return f"财务视角整体较稳健。{tldr['strength']}。估值侧需关注：{tldr['valuation']}"
        if any(f.severity == "high" for f in forensic.flags):
            return f"财务质量存在需要优先核实的问题：{tldr['risk']}。在核实红旗前，应降低对利润和估值倍数的置信度。"
        return f"财务表现处于中性区间。{tldr['strength']}；同时需要跟踪：{tldr['risk']}。"


def _select_row(df: pd.DataFrame, date: pd.Timestamp | None) -> pd.Series:
    sorted_df = df.sort_values("period_date", ascending=False)
    if date is not None:
        exact = sorted_df[sorted_df["period_date"].eq(date)]
        if not exact.empty:
            return exact.iloc[0]
        before = sorted_df[sorted_df["period_date"].le(date)]
        if not before.empty:
            return before.iloc[0]
    return sorted_df.iloc[0]


def _metric_table(metrics: pd.DataFrame, items: dict[str, str], target_date: pd.Timestamp, percentiles: dict[str, float]) -> str:
    rows = []
    df = metrics.sort_values("period_date", ascending=False)
    cur = _select_row(df, target_date)
    prev = df[df["period_date"].lt(cur["period_date"])].head(1)
    yoy = df[
        (df["period_date"].dt.year == cur["period_date"].year - 1)
        & (df["period_date"].dt.month == cur["period_date"].month)
        & (df["period_date"].dt.day == cur["period_date"].day)
    ]
    for label, col in items.items():
        value = cur.get(col, np.nan)
        rows.append(
            {
                "指标": label,
                "本期": _fmt_value(label, value),
                "上期": _fmt_value(label, prev.iloc[0].get(col, np.nan) if not prev.empty else np.nan),
                "去年同期": _fmt_value(label, yoy.iloc[0].get(col, np.nan) if not yoy.empty else np.nan),
                "同行分位": _fmt_pct(_peer_percentile_for_label(label, percentiles)),
                "评价": _metric_comment(label, value),
            }
        )
    return pd.DataFrame(rows).to_markdown(index=False)


def _compact_table(df: pd.DataFrame, cols: list[str]) -> str:
    if df.empty:
        return "信息不足"
    keep = [col for col in cols if col in df.columns]
    out = df[keep].copy()
    for col in keep:
        if col != "period_label":
            out[col] = out[col].map(lambda x: _fmt_value(col, x))
    return out.to_markdown(index=False)


def _warnings_block(warnings: list[str]) -> str:
    if not warnings:
        return ""
    unique = list(dict.fromkeys(warnings))
    return "\n".join(f"- 数据提示：{item}" for item in unique[:8])


def _industry_note(industry_profile: str) -> str:
    if industry_profile == "bank":
        return "- 行业口径：银行业；存货周转、现金转换周期、流动/速动比率、Altman Z-Score、普通工商企业债务/EBITDA 等指标不作为核心判断。"
    return ""


def _score_text(score) -> str:
    if not score.available:
        return f"信息不足({score.interpretation})"
    return f"{score.value:.2f}/{score.interpretation}"


def _latest_valuation_date(valuation: pd.DataFrame) -> str | None:
    if valuation.empty or "数据日期" not in valuation.columns:
        return None
    dates = pd.to_datetime(valuation["数据日期"], errors="coerce").dropna()
    if dates.empty:
        return None
    return dates.max().strftime("%Y-%m-%d")


def _peer_percentile_for_label(label: str, percentiles: dict[str, float]) -> float:
    mapping = {
        "ROE": "ROE-3年平均",
        "净利率": "净利率-3年平均",
        "总资产周转率": "总资产周转率-3年平均",
        "营收同比": "营业收入增长率-3年复合",
        "归母净利同比": "净利润增长率-3年复合",
        "PE(TTM)": "市盈率-TTM",
        "PB": "市净率-MRQ",
        "PS": "市销率-TTM",
        "PEG": "PEG",
    }
    return percentiles.get(mapping.get(label, label), np.nan)


def _fmt_value(label: str, value: object) -> str:
    if pd.isna(value):
        return "信息不足"
    value = float(value)
    percent_labels = {
        "毛利率",
        "净利率",
        "ROE",
        "ROA",
        "ROIC",
        "总资产周转率",
        "资产负债率",
        "营收同比",
        "归母净利同比",
        "扣非净利同比",
        "经营现金流同比",
        "销售收现比",
        "gross_margin",
        "net_margin",
        "roe",
        "roa",
        "roic",
        "total_asset_turnover",
        "debt_to_asset",
        "revenue_yoy",
        "net_profit_yoy",
        "non_gaap_net_profit_yoy",
        "operating_cashflow_yoy",
        "cash_received_to_revenue",
    }
    if label in percent_labels:
        return _fmt_pct(value)
    if label in {"FCF", "free_cashflow"}:
        return _fmt_money(value)
    return _fmt_num(value)


def _fmt_pct(value: object) -> str:
    if pd.isna(value):
        return "信息不足"
    return f"{float(value):.1%}"


def _fmt_money(value: object) -> str:
    if pd.isna(value):
        return "信息不足"
    return f"{float(value) / 100_000_000:.2f}亿元"


def _fmt_num(value: object) -> str:
    if pd.isna(value):
        return "信息不足"
    value = float(value)
    if abs(value) >= 100_000_000:
        return _fmt_money(value)
    return f"{value:.2f}"


def _to_float(value: object) -> float:
    try:
        if pd.isna(value):
            return np.nan
        return float(value)
    except Exception:
        return np.nan


def _history_percentile(valuation: pd.DataFrame, col: str, value: float) -> float:
    if valuation.empty or col not in valuation.columns or pd.isna(value):
        return np.nan
    df = valuation.copy()
    if "数据日期" in df.columns:
        latest_date = pd.to_datetime(df["数据日期"]).max()
        df = df[pd.to_datetime(df["数据日期"]) >= latest_date - pd.Timedelta(days=365 * 5)]
    values = pd.to_numeric(df[col], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if values.empty:
        return np.nan
    return float((values <= value).mean())


def _valuation_position(percentile: float) -> str:
    if pd.isna(percentile):
        return "信息不足"
    if percentile >= 0.8:
        return "偏高"
    if percentile <= 0.2:
        return "偏低"
    return "合理区间"


def _dividend_position(value: float) -> str:
    if pd.isna(value):
        return "信息不足"
    if value >= 0.04:
        return "高股息"
    if value <= 0.01:
        return "低股息"
    return "中等"


def _peer_median_row(df: pd.DataFrame) -> pd.Series:
    if df.empty or "代码" not in df.columns:
        return pd.Series(dtype=object)
    median = df[df["代码"].astype(str).eq("行业中值")]
    if not median.empty:
        return median.iloc[0]
    return pd.Series(dtype=object)


def _peer_value(row: pd.Series, label: str) -> float:
    mapping = {"PE(TTM)": "市盈率-TTM", "PB": "市净率-MRQ", "PS": "市销率-TTM", "PEG": "PEG"}
    return _to_float(row.get(mapping.get(label, ""), np.nan))


def _metric_comment(label: str, value: object) -> str:
    if pd.isna(value):
        return "信息不足"
    v = float(value)
    if label in {"ROE", "ROA", "ROIC"}:
        return "较强" if v > 0.15 else "偏弱" if v < 0.05 else "中性"
    if "负债率" in label:
        return "偏高" if v > 0.7 else "稳健" if v < 0.5 else "中性"
    if label in {"净现比", "销售收现比"}:
        return "良好" if v >= 1 else "偏弱"
    if "同比" in label:
        return "增长" if v > 0 else "下滑"
    return "观察"


def _row_to_dict(row: pd.Series) -> dict[str, Any]:
    return {str(key): value for key, value in row.items()}


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return None if pd.isna(value) else float(value)
    if isinstance(value, float) and pd.isna(value):
        return None
    if isinstance(value, (bool, str, int)) or value is None:
        return value
    return str(value)
