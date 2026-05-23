"""报告构建和 JSON 摘要测试。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from compare.peers import PeerComparison
from compare.trend import analyze_trends
from data.fetcher import CompanyBundle
from forensics.models import ModelScore
from forensics.red_flags import ForensicResult
from metrics.dupont import calculate_dupont
from metrics.ratios import calculate_financial_metrics
from report.builder import ReportBuilder
from tests.fixtures import sample_merged
from validate.reconcile import ReconcileResult


def test_report_build_summary_and_valuation_date(tmp_path: Path) -> None:
    merged = sample_merged()
    metrics = calculate_financial_metrics(merged)
    dupont = calculate_dupont(merged, metrics)
    trend = analyze_trends(merged, metrics)
    bundle = CompanyBundle(
        code="000001",
        market_code="SZ000001",
        period="2024Q3",
        company_info={"股票简称": "样本公司"},
        statements={},
        merged=merged,
        valuation=pd.DataFrame([{"数据日期": "2024-12-31", "PE(TTM)": 10, "市净率": 1.5, "市销率": 2, "PEG值": 1, "当日收盘价": 10}]),
        dividend=pd.DataFrame(),
        disclosures=pd.DataFrame(),
    )
    forensic = ForensicResult([], ModelScore("M", 0, "ok", True), ModelScore("Z", 3, "ok", True), 95)
    reconcile = ReconcileResult(True, [])
    peer = PeerComparison(peer_codes=["000002"], percentiles={"ROE-3年平均": 0.8})
    builder = ReportBuilder({"skill": {"id": "a-share-financial-analysis"}}, Path.cwd(), output_dir=tmp_path)
    markdown = builder.build(bundle, metrics, dupont, reconcile, peer, trend, forensic, pd.Timestamp("2024-09-30"))
    summary = builder.build_summary(bundle, metrics, dupont, reconcile, peer, trend, forensic, pd.Timestamp("2024-09-30"))
    assert "估值日期" in markdown
    assert summary["valuation"]["valuation_date"] == "2024-12-31"
    assert summary["reconcile"]["passed"] is True
