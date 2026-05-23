"""端到端验证脚本并生成测试报告。"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "data" / "reports"
VALIDATION_RUN_DIR = REPORT_DIR / "validation_runs"


@dataclass
class CheckResult:
    name: str
    status: str
    seconds: float
    detail: str


def run_command(name: str, command: list[str], expect_success: bool = True, timeout: int = 180) -> CheckResult:
    started = datetime.now()
    proc = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=timeout)
    seconds = (datetime.now() - started).total_seconds()
    ok = proc.returncode == 0 if expect_success else proc.returncode != 0
    status = "PASS" if ok else "FAIL"
    output = (proc.stdout + "\n" + proc.stderr).strip()
    detail = output[-2000:] if output else "无输出"
    return CheckResult(name, status, seconds, detail)


def latest_file(pattern: str) -> Path:
    files = sorted(VALIDATION_RUN_DIR.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FileNotFoundError(pattern)
    return files[0]


def inspect_integration_outputs() -> CheckResult:
    started = datetime.now()
    try:
        md_path = latest_file("financial_analysis_600519_2024Q3_*.md")
        json_path = latest_file("financial_analysis_600519_2024Q3_*.json")
        md = md_path.read_text(encoding="utf-8")
        data = json.loads(json_path.read_text(encoding="utf-8"))
        required_sections = [
            "## 0. 数据来源与口径",
            "## 1. 结论速览 TL;DR",
            "## 2. 盈利能力",
            "## 6. 盈余质量 & 财务红旗",
            "## 7. 估值速览",
            "## 8. 综合研判",
        ]
        missing = [section for section in required_sections if section not in md]
        assertions = [
            not missing,
            data["company"]["code"] == "600519",
            data["period"]["actual_label"] == "2024Q3",
            data["reconcile"]["passed"] is True,
            "gross_margin" in data["metrics"],
            data["valuation"]["valuation_date"] is not None,
            data["forensics"]["red_flag_count"] >= 0,
        ]
        ok = all(assertions)
        detail = (
            f"Markdown={md_path.name}; JSON={json_path.name}; "
            f"missing_sections={missing}; red_flags={data['forensics']['red_flag_count']}; "
            f"valuation_date={data['valuation']['valuation_date']}"
        )
        return CheckResult("集成产物结构校验", "PASS" if ok else "FAIL", (datetime.now() - started).total_seconds(), detail)
    except Exception as exc:
        return CheckResult("集成产物结构校验", "FAIL", (datetime.now() - started).total_seconds(), repr(exc))


def write_report(results: list[CheckResult]) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = REPORT_DIR / f"test_report_{ts}.md"
    passed = sum(1 for result in results if result.status == "PASS")
    failed = len(results) - passed
    lines = [
        f"# 测试验证报告 | a-share-financial-analysis | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        f"## 总览",
        "",
        f"- 结论：{'通过' if failed == 0 else '存在失败项'}",
        f"- 检查项：{len(results)}",
        f"- 通过：{passed}",
        f"- 失败：{failed}",
        "",
        "## 检查明细",
        "",
        "| 检查项 | 状态 | 耗时秒 | 说明 |",
        "|:--|:--|--:|:--|",
    ]
    for result in results:
        detail = result.detail.replace("\n", "<br>")
        lines.append(f"| {result.name} | {result.status} | {result.seconds:.2f} | {detail} |")
    lines.extend(
        [
            "",
            "## 覆盖范围",
            "",
            "- 静态编译：`src` 与 `tests` 全量 Python 文件。",
            "- 单元测试：代码规范化、科目映射、PDF 行表解析、勾稽、指标公式、红旗规则、股息率、报告摘要。",
            "- 集成测试：`600519 2024Q3` 从缓存/结构化源跑通三表、指标、同行、估值、红旗、Markdown 与 JSON 输出。",
            "- 参数校验：非法股票代码应失败。",
            "",
            "## 残余风险",
            "",
            "- PDF 真实下载解析依赖巨潮页面和 PDF 表格质量，本次以行表解析单元测试覆盖核心映射逻辑。",
            "- LLM 润色默认关闭；本次验证确认数值计算和报告生成不依赖 LLM。",
            "- 个别 AkShare 上游接口可能短暂不可用，工程会优雅降级并在报告中标注数据提示。",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    VALIDATION_RUN_DIR.mkdir(parents=True, exist_ok=True)
    results: list[CheckResult] = []
    py = sys.executable
    results.append(run_command("静态编译", [py, "-m", "compileall", "src", "tests"], timeout=60))
    results.append(run_command("全量 pytest", [py, "-m", "pytest"], timeout=120))
    results.append(
        run_command(
            "真实股票端到端链路",
            [
                py,
                "src/main.py",
                "--code",
                "600519",
                "--period",
                "2024Q3",
                "--once",
                "--no-llm",
                "--output-format",
                "both",
                "--output-dir",
                str(VALIDATION_RUN_DIR),
            ],
            timeout=240,
        )
    )
    results.append(inspect_integration_outputs())
    results.append(
        run_command(
            "非法代码参数校验",
            [py, "src/main.py", "--code", "123", "--once", "--no-llm", "--output-format", "json", "--output-dir", str(VALIDATION_RUN_DIR)],
            expect_success=False,
            timeout=30,
        )
    )
    report = write_report(results)
    print(f"测试报告已生成: {report}")
    for result in results:
        print(f"{result.status} {result.name} ({result.seconds:.2f}s)")
    return 0 if all(result.status == "PASS" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
