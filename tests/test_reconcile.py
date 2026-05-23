"""勾稽校验最小自检。"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from validate.reconcile import validate_reconciliation


def _config() -> dict:
    return {
        "thresholds": {
            "reconcile": {
                "balance_sheet_abs_tolerance": 1,
                "balance_sheet_rel_tolerance": 0.0001,
                "profit_abs_tolerance": 1,
                "profit_rel_tolerance": 0.0001,
                "cash_abs_tolerance": 1,
                "cash_rel_tolerance": 0.0001,
            }
        }
    }


def test_balance_sheet_tamper_is_detected() -> None:
    df = pd.DataFrame(
        [
            {
                "period_date": pd.Timestamp("2024-12-31"),
                "period_label": "2024A",
                "total_assets": 100,
                "total_liabilities": 40,
                "total_equity": 60,
                "net_profit": 10,
                "total_profit": 13,
                "income_tax": 3,
                "begin_cash_equivalents": 1,
                "cash_net_increase": 2,
                "end_cash_equivalents": 3,
            }
        ]
    )
    ok = validate_reconciliation(df, _config())
    assert ok.passed
    tampered = df.copy()
    tampered.loc[0, "total_assets"] = 120
    bad = validate_reconciliation(tampered, _config())
    assert not bad.passed
    assert any(issue.check == "资产负债表恒等式" for issue in bad.issues)
