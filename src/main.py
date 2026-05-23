"""入口：跑完整 A 股财报分析链路。"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from compare.peers import PeerAnalyzer
from compare.trend import analyze_trends
from data.fetcher import FinancialDataFetcher
from data.mapping import period_to_report_date
from forensics.red_flags import scan_red_flags
from metrics.dupont import calculate_dupont
from metrics.ratios import calculate_financial_metrics
from report.builder import ReportBuilder
from validate.reconcile import assert_reconciliation, validate_reconciliation


def load_config(path: Path) -> dict[str, Any]:
    """读取配置文件。"""

    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="A股财报分析助手")
    parser.add_argument("--code", required=True, help="6 位 A 股代码，如 600519")
    parser.add_argument("--period", default=None, help="报告期，如 2024Q3、2023A；缺省取最新披露期")
    parser.add_argument("--peers", default="", help="手填同行代码，逗号分隔，如 000858,000568")
    parser.add_argument("--depth", choices=["quick", "standard", "deep"], default=None, help="分析深度")
    parser.add_argument("--config", default=str(ROOT / "config.yaml"), help="配置文件路径")
    parser.add_argument("--once", action="store_true", help="单次运行并输出报告")
    parser.add_argument("--strict", action="store_true", help="关键勾稽失败时立即停止")
    parser.add_argument("--no-llm", action="store_true", help="禁用 LLM 文字润色")
    parser.add_argument("--output-format", choices=["md", "json", "both"], default="md", help="输出格式")
    parser.add_argument("--output-dir", default=None, help="报告输出目录；缺省为 data/reports")
    return parser.parse_args()


def resolve_target_date(merged: pd.DataFrame, period: str | None) -> pd.Timestamp:
    """根据用户报告期选择可用报告日。"""

    sorted_df = merged.sort_values("period_date", ascending=False)
    if not period:
        return sorted_df.iloc[0]["period_date"]
    requested = period_to_report_date(period)
    exact = sorted_df[sorted_df["period_date"].eq(requested)]
    if not exact.empty:
        return exact.iloc[0]["period_date"]
    before = sorted_df[sorted_df["period_date"].le(requested)]
    if not before.empty:
        return before.iloc[0]["period_date"]
    raise ValueError(f"报告期 {period} 未披露或无可用数据")


def run(args: argparse.Namespace) -> list[Path]:
    """执行完整链路并返回报告路径列表。"""

    config = load_config(Path(args.config))
    depth = args.depth or config.get("analysis", {}).get("default_depth", "standard")
    manual_peers = [item.strip() for item in args.peers.split(",") if item.strip()]

    fetcher = FinancialDataFetcher(config, ROOT)
    bundle = fetcher.fetch_bundle(args.code, args.period, depth)
    target_date = resolve_target_date(bundle.merged, args.period)
    analysis_merged = bundle.merged[bundle.merged["period_date"].le(target_date)].copy()
    bundle = replace(bundle, merged=analysis_merged)
    config["analysis_context"] = {
        **config.get("analysis_context", {}),
        "industry_profile": bundle.company_info.get("industry_profile", "general"),
    }

    reconcile = validate_reconciliation(bundle.merged, config, target_date)
    strict = args.strict or bool(config.get("analysis", {}).get("strict_reconcile_by_default", False))
    if strict:
        assert_reconciliation(reconcile)

    metrics = calculate_financial_metrics(bundle.merged)
    dupont = calculate_dupont(bundle.merged, metrics)
    peer = PeerAnalyzer(config, fetcher).analyze(bundle.code, manual_peers or None)
    trend = analyze_trends(
        bundle.merged,
        metrics,
        annual_years=int(config.get("analysis", {}).get("annual_years", 5)),
        quarters=int(config.get("analysis", {}).get("quarterly_periods", 8)),
    )
    forensic = scan_red_flags(bundle.merged, metrics, bundle.valuation, peer.percentiles, config)

    builder = ReportBuilder(config, ROOT, output_dir=Path(args.output_dir) if args.output_dir else None)
    period_label = str(bundle.merged[bundle.merged["period_date"].eq(target_date)].iloc[0]["period_label"])
    paths: list[Path] = []
    if args.output_format in {"md", "both"}:
        markdown = builder.build(
            bundle=bundle,
            metrics=metrics,
            dupont=dupont,
            reconcile=reconcile,
            peer=peer,
            trend=trend,
            forensic=forensic,
            target_date=target_date,
            use_llm=not args.no_llm,
        )
        md_path = builder.save(bundle.code, period_label, markdown)
        paths.append(md_path)
        print(f"Markdown 报告已生成: {md_path}")
    if args.output_format in {"json", "both"}:
        summary = builder.build_summary(
            bundle=bundle,
            metrics=metrics,
            dupont=dupont,
            reconcile=reconcile,
            peer=peer,
            trend=trend,
            forensic=forensic,
            target_date=target_date,
            run_meta={
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "depth": depth,
                "llm_enabled": bool(config.get("llm", {}).get("enabled", False) and not args.no_llm),
                "manual_peers": manual_peers,
            },
        )
        json_path = builder.save_json(bundle.code, period_label, summary)
        paths.append(json_path)
        print(f"JSON 摘要已生成: {json_path}")
    print(f"勾稽校验: {reconcile.summary()}")
    print(f"红旗预警: {len(forensic.flags)} 条")
    return paths


if __name__ == "__main__":
    try:
        run(parse_args())
    except Exception as exc:
        print(f"运行失败: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
