"""三表勾稽校验。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


class DataQualityError(RuntimeError):
    """关键勾稽失败且配置要求停止时抛出。"""


@dataclass
class ReconcileIssue:
    """单条勾稽问题。"""

    period: str
    check: str
    severity: str
    message: str
    diff: float | None = None


@dataclass
class ReconcileResult:
    """勾稽结果。"""

    passed: bool
    issues: list[ReconcileIssue]

    @property
    def critical_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "critical")

    @property
    def warning_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "warning")

    def summary(self) -> str:
        if self.passed:
            return "通过"
        return f"异常: critical={self.critical_count}, warning={self.warning_count}"


def validate_reconciliation(
    merged: pd.DataFrame,
    config: dict[str, Any],
    target_date: pd.Timestamp | None = None,
) -> ReconcileResult:
    """执行资产负债表、利润表、现金流量表和跨表勾稽。

    关键勾稽不通过时会返回 critical issue；调用方可按 strict 配置决定是否终止。
    """

    thresholds = config.get("thresholds", {}).get("reconcile", {})
    rows = merged.copy()
    if target_date is not None:
        selected = rows[rows["period_date"] == target_date]
        if not selected.empty:
            rows = selected
    rows = rows.sort_values("period_date", ascending=True)

    issues: list[ReconcileIssue] = []
    for _, row in rows.iterrows():
        period = str(row.get("period_label", row.get("period_date", "")))
        _check_identity(
            issues,
            period,
            "资产负债表恒等式",
            _num(row, "total_assets"),
            _num(row, "total_liabilities") + _num(row, "total_equity"),
            thresholds.get("balance_sheet_abs_tolerance", 1_000_000),
            thresholds.get("balance_sheet_rel_tolerance", 0.005),
            "资产总计应等于负债合计加所有者权益合计",
            severity="critical",
        )
        if _has(row, "total_liab_equity"):
            _check_identity(
                issues,
                period,
                "负债权益合计",
                _num(row, "total_assets"),
                _num(row, "total_liab_equity"),
                thresholds.get("balance_sheet_abs_tolerance", 1_000_000),
                thresholds.get("balance_sheet_rel_tolerance", 0.005),
                "资产总计应等于负债和所有者权益总计",
                severity="critical",
            )

        _check_identity(
            issues,
            period,
            "利润表净利润勾稽",
            _num(row, "net_profit"),
            _num(row, "total_profit") - _num(row, "income_tax"),
            thresholds.get("profit_abs_tolerance", 1_000_000),
            thresholds.get("profit_rel_tolerance", 0.03),
            "净利润应约等于利润总额减所得税费用",
            severity="critical",
        )
        if _has(row, "minority_interest"):
            _check_identity(
                issues,
                period,
                "归母与少数股东损益",
                _num(row, "net_profit"),
                _num(row, "net_profit_attributable") + _num(row, "minority_interest"),
                thresholds.get("profit_abs_tolerance", 1_000_000),
                thresholds.get("profit_rel_tolerance", 0.03),
                "净利润应约等于归母净利润加少数股东损益",
                severity="warning",
            )

        _check_identity(
            issues,
            period,
            "现金流量表期末现金",
            _num(row, "end_cash_equivalents"),
            _num(row, "begin_cash_equivalents") + _num(row, "cash_net_increase"),
            thresholds.get("cash_abs_tolerance", 50_000_000),
            thresholds.get("cash_rel_tolerance", 0.5),
            "期末现金等价物应约等于期初余额加现金净增加额",
            severity="warning",
        )
        _check_cash_vs_balance_sheet(issues, period, row, thresholds)

    cross_rows = merged.sort_values("period_date", ascending=True)
    if target_date is not None:
        cross_rows = cross_rows[cross_rows["period_date"].le(target_date)].tail(8)
    _check_cross_statement_logic(issues, cross_rows)
    passed = not any(issue.severity == "critical" for issue in issues)
    return ReconcileResult(passed=passed, issues=issues)


def assert_reconciliation(result: ReconcileResult) -> None:
    """关键勾稽失败时终止流程。"""

    if not result.passed:
        messages = "\n".join(f"{i.period} {i.check}: {i.message}" for i in result.issues if i.severity == "critical")
        raise DataQualityError("关键勾稽失败，停止计算:\n" + messages)


def _check_identity(
    issues: list[ReconcileIssue],
    period: str,
    check: str,
    lhs: float,
    rhs: float,
    abs_tol: float,
    rel_tol: float,
    message: str,
    severity: str,
) -> None:
    if np.isnan(lhs) or np.isnan(rhs):
        issues.append(ReconcileIssue(period, check, "warning", f"缺少字段，无法校验: {message}"))
        return
    diff = lhs - rhs
    allowed = max(abs_tol, abs(lhs) * rel_tol)
    if abs(diff) > allowed:
        issues.append(
            ReconcileIssue(
                period=period,
                check=check,
                severity=severity,
                message=f"{message}；差异={diff:,.0f}，容忍={allowed:,.0f}",
                diff=float(diff),
            )
        )


def _check_cash_vs_balance_sheet(
    issues: list[ReconcileIssue],
    period: str,
    row: pd.Series,
    thresholds: dict[str, Any],
) -> None:
    cash_cf = _num(row, "end_cash_equivalents")
    cash_bs = _num(row, "cash_monetary")
    if np.isnan(cash_cf) or np.isnan(cash_bs) or cash_bs == 0:
        return
    diff = cash_bs - cash_cf
    allowed = max(thresholds.get("cash_abs_tolerance", 50_000_000), abs(cash_bs) * thresholds.get("cash_rel_tolerance", 0.5))
    if abs(diff) > allowed:
        issues.append(
            ReconcileIssue(
                period,
                "现金流与货币资金口径",
                "warning",
                "期末现金及等价物与资产负债表货币资金差异较大，可能包含受限资金、定期存款或口径差异",
                float(diff),
            )
        )


def _check_cross_statement_logic(issues: list[ReconcileIssue], rows: pd.DataFrame) -> None:
    for idx in range(1, len(rows)):
        row = rows.iloc[idx]
        prev = rows.iloc[idx - 1]
        period = str(row.get("period_label", ""))
        retained_change = _num(row, "unassigned_profit") - _num(prev, "unassigned_profit")
        net_profit = _num(row, "net_profit_attributable")
        if not np.isnan(retained_change) and not np.isnan(net_profit) and abs(net_profit) > 1:
            if abs(retained_change - net_profit) > max(abs(net_profit) * 2.0, 100_000_000):
                issues.append(
                    ReconcileIssue(
                        period,
                        "未分配利润跨表关系",
                        "warning",
                        "未分配利润变动与归母净利润差异较大，可能由分红、提取盈余公积、会计调整导致，需结合权益变动表核实",
                        float(retained_change - net_profit),
                    )
                )
        cfo = _num(row, "operating_cashflow")
        da = _num(row, "depreciation_amortization")
        if not np.isnan(cfo) and not np.isnan(net_profit) and not np.isnan(da) and net_profit > 0:
            if cfo + da < net_profit * 0.3:
                issues.append(
                    ReconcileIssue(
                        period,
                        "净利润与经营现金流",
                        "warning",
                        "经营现金流与净利润、折旧摊销关系偏弱，需进一步拆解营运资本变化",
                        float(cfo + da - net_profit),
                    )
                )


def _num(row: pd.Series, key: str) -> float:
    value = row.get(key, np.nan)
    try:
        if pd.isna(value):
            return np.nan
        return float(value)
    except Exception:
        return np.nan


def _has(row: pd.Series, key: str) -> bool:
    return key in row.index and not pd.isna(row.get(key))
