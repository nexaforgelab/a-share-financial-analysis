"""标准科目映射与报表归一化。

数据源返回的 A 股科目名称会随源、年度、行业和报表模板变化。本文件把常见
Eastmoney 英文字段、Sina 中文字段和 PDF 表格科目归一到统一字段，指标层只
消费这些标准字段。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

import numpy as np
import pandas as pd


STANDARD_UNIT = "CNY_yuan"


@dataclass(frozen=True)
class FieldSpec:
    """标准字段定义。"""

    name: str
    statement: str
    cn_name: str
    aliases: tuple[str, ...]


FIELD_SPECS: tuple[FieldSpec, ...] = (
    # 资产负债表
    FieldSpec("total_assets", "balance", "资产总计", ("TOTAL_ASSETS", "资产总计", "总资产", "资产合计")),
    FieldSpec("total_liabilities", "balance", "负债合计", ("TOTAL_LIABILITIES", "负债合计", "总负债", "负债总计")),
    FieldSpec("total_equity", "balance", "所有者权益合计", ("TOTAL_EQUITY", "所有者权益合计", "股东权益合计", "权益合计")),
    FieldSpec("total_parent_equity", "balance", "归母权益", ("TOTAL_PARENT_EQUITY", "归属于母公司股东权益合计", "归属于母公司所有者权益合计")),
    FieldSpec("total_liab_equity", "balance", "负债和权益合计", ("TOTAL_LIAB_EQUITY", "负债和所有者权益总计", "负债和股东权益总计")),
    FieldSpec("current_assets", "balance", "流动资产合计", ("TOTAL_CURRENT_ASSETS", "流动资产合计")),
    FieldSpec("current_liabilities", "balance", "流动负债合计", ("TOTAL_CURRENT_LIAB", "流动负债合计")),
    FieldSpec("cash_monetary", "balance", "货币资金", ("MONETARYFUNDS", "货币资金")),
    FieldSpec("accounts_receivable", "balance", "应收账款", ("ACCOUNTS_RECE", "应收账款")),
    FieldSpec("notes_receivable", "balance", "应收票据", ("NOTE_RECE", "应收票据")),
    FieldSpec("notes_accounts_receivable", "balance", "应收票据及应收账款", ("NOTE_ACCOUNTS_RECE", "应收票据及应收账款")),
    FieldSpec("prepayment", "balance", "预付款项", ("PREPAYMENT", "预付款项")),
    FieldSpec("other_receivables", "balance", "其他应收款", ("OTHER_RECE", "其他应收款", "TOTAL_OTHER_RECE")),
    FieldSpec("inventory", "balance", "存货", ("INVENTORY", "存货")),
    FieldSpec("fixed_assets", "balance", "固定资产", ("FIXED_ASSET", "固定资产")),
    FieldSpec("construction_in_progress", "balance", "在建工程", ("CIP", "在建工程")),
    FieldSpec("intangible_assets", "balance", "无形资产", ("INTANGIBLE_ASSET", "无形资产")),
    FieldSpec("goodwill", "balance", "商誉", ("GOODWILL", "商誉")),
    FieldSpec("short_term_borrowing", "balance", "短期借款", ("SHORT_LOAN", "短期借款")),
    FieldSpec("long_term_borrowing", "balance", "长期借款", ("LONG_LOAN", "长期借款")),
    FieldSpec("bonds_payable", "balance", "应付债券", ("BOND_PAYABLE", "应付债券")),
    FieldSpec("lease_liability", "balance", "租赁负债", ("LEASE_LIAB", "租赁负债")),
    FieldSpec("notes_payable", "balance", "应付票据", ("NOTE_PAYABLE", "应付票据")),
    FieldSpec("accounts_payable", "balance", "应付账款", ("ACCOUNTS_PAYABLE", "应付账款")),
    FieldSpec("notes_accounts_payable", "balance", "应付票据及应付账款", ("NOTE_ACCOUNTS_PAYABLE", "应付票据及应付账款")),
    FieldSpec("contract_liabilities", "balance", "合同负债", ("CONTRACT_LIAB", "合同负债", "预收款项")),
    FieldSpec("unassigned_profit", "balance", "未分配利润", ("UNASSIGN_RPOFIT", "未分配利润")),
    FieldSpec("share_capital", "balance", "股本", ("SHARE_CAPITAL", "股本", "实收资本（或股本）")),
    # 利润表
    FieldSpec("revenue", "income", "营业收入", ("OPERATE_INCOME", "TOTAL_OPERATE_INCOME", "营业收入", "营业总收入")),
    FieldSpec("operating_cost", "income", "营业成本", ("OPERATE_COST", "营业成本")),
    FieldSpec("total_operating_cost", "income", "营业总成本", ("TOTAL_OPERATE_COST", "营业总成本")),
    FieldSpec("taxes_surcharges", "income", "税金及附加", ("OPERATE_TAX_ADD", "税金及附加", "营业税金及附加")),
    FieldSpec("selling_expense", "income", "销售费用", ("SALE_EXPENSE", "销售费用")),
    FieldSpec("admin_expense", "income", "管理费用", ("MANAGE_EXPENSE", "管理费用")),
    FieldSpec("rd_expense", "income", "研发费用", ("RESEARCH_EXPENSE", "研发费用", "ME_RESEARCH_EXPENSE")),
    FieldSpec("finance_expense", "income", "财务费用", ("FINANCE_EXPENSE", "财务费用")),
    FieldSpec("interest_expense", "income", "利息费用", ("FE_INTEREST_EXPENSE", "利息费用", "其中:利息费用")),
    FieldSpec("interest_income", "income", "利息收入", ("FE_INTEREST_INCOME", "利息收入", "其中:利息收入")),
    FieldSpec("asset_impairment_loss", "income", "资产减值损失", ("ASSET_IMPAIRMENT_LOSS", "ASSET_IMPAIRMENT_INCOME", "资产减值损失")),
    FieldSpec("credit_impairment_loss", "income", "信用减值损失", ("CREDIT_IMPAIRMENT_LOSS", "CREDIT_IMPAIRMENT_INCOME", "信用减值损失")),
    FieldSpec("investment_income", "income", "投资收益", ("INVEST_INCOME", "投资收益")),
    FieldSpec("other_income", "income", "其他收益", ("OTHER_INCOME", "其他收益")),
    FieldSpec("nonbusiness_income", "income", "营业外收入", ("NONBUSINESS_INCOME", "营业外收入")),
    FieldSpec("nonbusiness_expense", "income", "营业外支出", ("NONBUSINESS_EXPENSE", "营业外支出")),
    FieldSpec("operating_profit", "income", "营业利润", ("OPERATE_PROFIT", "营业利润")),
    FieldSpec("total_profit", "income", "利润总额", ("TOTAL_PROFIT", "利润总额")),
    FieldSpec("income_tax", "income", "所得税费用", ("INCOME_TAX", "所得税费用")),
    FieldSpec("net_profit", "income", "净利润", ("NETPROFIT", "净利润")),
    FieldSpec("net_profit_attributable", "income", "归母净利润", ("PARENT_NETPROFIT", "归属于母公司股东的净利润", "归属于母公司所有者的净利润")),
    FieldSpec("non_gaap_net_profit", "income", "扣非归母净利润", ("DEDUCT_PARENT_NETPROFIT", "扣除非经常性损益后的归属于母公司股东的净利润", "扣除非经常性损益后的净利润")),
    FieldSpec("minority_interest", "income", "少数股东损益", ("MINORITY_INTEREST", "少数股东损益")),
    # 现金流量表
    FieldSpec("cash_received_sales", "cashflow", "销售收现", ("SALES_SERVICES", "销售商品、提供劳务收到的现金", "销售商品提供劳务收到的现金")),
    FieldSpec("cash_paid_goods_services", "cashflow", "购买商品劳务付现", ("BUY_SERVICES", "购买商品、接受劳务支付的现金", "购买商品接受劳务支付的现金")),
    FieldSpec("operating_cashflow", "cashflow", "经营活动现金流量净额", ("NETCASH_OPERATE", "经营活动产生的现金流量净额")),
    FieldSpec("investing_cashflow", "cashflow", "投资活动现金流量净额", ("NETCASH_INVEST", "投资活动产生的现金流量净额")),
    FieldSpec("financing_cashflow", "cashflow", "筹资活动现金流量净额", ("NETCASH_FINANCE", "筹资活动产生的现金流量净额")),
    FieldSpec("capex", "cashflow", "购建长期资产支付现金", ("CONSTRUCT_LONG_ASSET", "购建固定资产、无形资产和其他长期资产支付的现金")),
    FieldSpec("cash_net_increase", "cashflow", "现金净增加额", ("CCE_ADD", "现金及现金等价物净增加额")),
    FieldSpec("begin_cash_equivalents", "cashflow", "期初现金及现金等价物", ("BEGIN_CASH_EQUIVALENTS", "期初现金及现金等价物余额")),
    FieldSpec("end_cash_equivalents", "cashflow", "期末现金及现金等价物", ("END_CASH_EQUIVALENTS", "期末现金及现金等价物余额")),
    FieldSpec("depreciation_fixed", "cashflow", "固定资产折旧", ("FA_IR_DEPR", "固定资产折旧", "固定资产折旧、油气资产折耗、生产性生物资产折旧")),
    FieldSpec("depreciation_other", "cashflow", "其他折旧", ("OILGAS_BIOLOGY_DEPR", "OILGAS_BIOLOGY_DEPR", "IR_DEPR")),
    FieldSpec("amortization_intangible", "cashflow", "无形资产摊销", ("IA_AMORTIZE", "无形资产摊销")),
    FieldSpec("amortization_long_prepaid", "cashflow", "长期待摊费用摊销", ("LPE_AMORTIZE", "长期待摊费用摊销")),
    FieldSpec("amortization_right_use", "cashflow", "使用权资产折旧", ("USERIGHT_ASSET_AMORTIZE", "使用权资产折旧")),
)


FIELD_BY_STATEMENT: dict[str, tuple[FieldSpec, ...]] = {
    statement: tuple(spec for spec in FIELD_SPECS if spec.statement == statement)
    for statement in {"balance", "income", "cashflow"}
}


def compact_column_name(name: object) -> str:
    """统一列名用于模糊匹配。"""

    return (
        str(name)
        .strip()
        .replace(" ", "")
        .replace("\u3000", "")
        .replace("：", ":")
        .replace("（", "(")
        .replace("）", ")")
    )


def to_number(value: object) -> float:
    """把含逗号、百分号、破折号的单元格安全转为 float。"""

    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan
    if isinstance(value, (int, float, np.integer, np.floating)):
        return float(value)
    text = str(value).strip()
    if text in {"", "-", "--", "—", "nan", "None", "不适用"}:
        return np.nan
    negative = text.startswith("(") and text.endswith(")")
    text = (
        text.replace(",", "")
        .replace("%", "")
        .replace("元", "")
        .replace("万元", "")
        .replace("亿元", "")
        .replace(" ", "")
    )
    text = text.strip("()")
    try:
        number = float(text)
    except ValueError:
        return np.nan
    return -number if negative else number


def parse_report_date(value: object) -> pd.Timestamp | pd.NaT:
    """解析 Eastmoney/Sina/PDF 常见报告日期。"""

    if value is None or pd.isna(value):
        return pd.NaT
    text = str(value).strip()
    if not text:
        return pd.NaT
    if text.endswith(".0"):
        text = text[:-2]
    candidates = [text, text[:19], text[:10], text[:8]]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y%m%d", "%Y/%m/%d"):
        for candidate in candidates:
            if not candidate:
                continue
            try:
                return pd.Timestamp(datetime.strptime(candidate, fmt))
            except ValueError:
                continue
    # 兼容“2024年9月30日”。
    zh_match = (
        text.replace("年", "-")
        .replace("月", "-")
        .replace("日", "")
        .replace(".", "-")
    )
    for fmt in ("%Y-%m-%d",):
        try:
            return pd.Timestamp(datetime.strptime(zh_match, fmt))
        except ValueError:
            continue
    try:
        return pd.to_datetime(value)
    except Exception:
        return pd.NaT


def report_date_to_period_label(date: pd.Timestamp | pd.NaT) -> str:
    """把报告日转换为 2024Q3/2023A 形式。"""

    if pd.isna(date):
        return ""
    month_day = (int(date.month), int(date.day))
    quarter_map = {(3, 31): "Q1", (6, 30): "H1", (9, 30): "Q3", (12, 31): "A"}
    suffix = quarter_map.get(month_day, f"{date.month:02d}{date.day:02d}")
    return f"{date.year}{suffix}"


def period_to_report_date(period: str) -> pd.Timestamp:
    """解析用户输入报告期，如 2024Q3、2023A、2024-09-30。"""

    text = period.strip().upper()
    if len(text) == 8 and text.isdigit():
        return pd.Timestamp(datetime.strptime(text, "%Y%m%d"))
    if "-" in text or "/" in text:
        return pd.Timestamp(pd.to_datetime(text))
    if len(text) >= 5 and text[:4].isdigit():
        year = int(text[:4])
        suffix = text[4:]
        mapping = {
            "Q1": (3, 31),
            "1Q": (3, 31),
            "一季": (3, 31),
            "H1": (6, 30),
            "Q2": (6, 30),
            "半年报": (6, 30),
            "中报": (6, 30),
            "Q3": (9, 30),
            "三季": (9, 30),
            "A": (12, 31),
            "Y": (12, 31),
            "FY": (12, 31),
            "年报": (12, 31),
        }
        if suffix in mapping:
            month, day = mapping[suffix]
            return pd.Timestamp(year=year, month=month, day=day)
    raise ValueError(f"无法解析报告期: {period}")


def find_column(df: pd.DataFrame, aliases: Iterable[str]) -> str | None:
    """按大小写和中文紧凑名称匹配字段。"""

    exact = {str(col): col for col in df.columns}
    upper = {str(col).upper(): col for col in df.columns}
    compact = {compact_column_name(col).upper(): col for col in df.columns}
    for alias in aliases:
        if alias in exact:
            return exact[alias]
        if alias.upper() in upper:
            return upper[alias.upper()]
        key = compact_column_name(alias).upper()
        if key in compact:
            return compact[key]
    return None


def normalize_statement(df: pd.DataFrame, statement: str, source: str) -> pd.DataFrame:
    """把单张原始报表映射为统一字段。

    返回值每行代表一个报告期，金额字段统一为人民币元；数据源原字段名不会暴露
    给指标层，但元信息会保留 source、unit、currency、report_scope。
    """

    if statement not in FIELD_BY_STATEMENT:
        raise ValueError(f"未知报表类型: {statement}")
    if df.empty:
        return pd.DataFrame()

    result = pd.DataFrame(index=df.index)
    date_col = find_column(df, ("REPORT_DATE", "报告日", "报告日期", "截止日期"))
    if date_col is None:
        raise ValueError(f"{source}:{statement} 缺少报告日期字段")
    result["period_date"] = df[date_col].map(parse_report_date)
    result["period_label"] = result["period_date"].map(report_date_to_period_label)

    for meta_name, aliases in {
        "company_name": ("SECURITY_NAME_ABBR", "股票简称", "简称", "名称"),
        "code": ("SECURITY_CODE", "代码", "股票代码"),
        "currency": ("CURRENCY", "币种"),
        "report_type": ("REPORT_TYPE", "REPORT_DATE_NAME", "类型"),
        "notice_date": ("NOTICE_DATE", "公告日期"),
        "update_date": ("UPDATE_DATE", "更新日期"),
        "audit_opinion": ("OPINION_TYPE", "审计意见"),
    }.items():
        col = find_column(df, aliases)
        result[meta_name] = df[col] if col is not None else np.nan

    for spec in FIELD_BY_STATEMENT[statement]:
        col = find_column(df, (spec.name, *spec.aliases))
        result[spec.name] = df[col].map(to_number) if col is not None else np.nan

    result["source"] = source
    result["statement"] = statement
    result["unit"] = STANDARD_UNIT
    result["report_scope"] = "合并报表"
    result = result.dropna(subset=["period_date"]).drop_duplicates("period_date", keep="first")
    result = result.sort_values("period_date", ascending=False).reset_index(drop=True)
    return result


def merge_statements(balance: pd.DataFrame, income: pd.DataFrame, cashflow: pd.DataFrame) -> pd.DataFrame:
    """按报告期合并三表，保留字段来源和元数据。"""

    frames = []
    for frame in (balance, income, cashflow):
        if frame is not None and not frame.empty:
            frames.append(frame.copy())
    if not frames:
        return pd.DataFrame()

    merged: pd.DataFrame | None = None
    for frame in frames:
        non_meta = [
            col
            for col in frame.columns
            if col
            not in {
                "statement",
                "source",
                "unit",
                "report_scope",
                "company_name",
                "code",
                "currency",
                "report_type",
                "notice_date",
                "update_date",
                "audit_opinion",
            }
        ]
        meta = [col for col in frame.columns if col not in non_meta]
        keep = ["period_date", "period_label"] + [col for col in non_meta if col not in {"period_date", "period_label"}]
        if merged is None:
            merged = frame[keep + [col for col in meta if col not in {"statement"}]].copy()
        else:
            merged = merged.merge(frame[keep], on=["period_date", "period_label"], how="outer")
            for col in ("company_name", "code", "currency", "report_type", "unit", "report_scope"):
                if col not in merged.columns and col in frame.columns:
                    merged[col] = frame[col]

    assert merged is not None
    for col in ("company_name", "code", "currency", "report_type", "unit", "report_scope"):
        if col in merged.columns:
            merged[col] = merged[col].ffill().bfill()
    merged["data_sources"] = ",".join(sorted({str(x) for f in frames for x in f.get("source", pd.Series(dtype=str)).dropna().unique()}))
    return merged.sort_values("period_date", ascending=False).reset_index(drop=True)


def add_derived_statement_fields(df: pd.DataFrame) -> pd.DataFrame:
    """补充指标计算常用的合成字段。"""

    out = df.copy()
    for col in (
        "short_term_borrowing",
        "long_term_borrowing",
        "bonds_payable",
        "lease_liability",
        "notes_payable",
        "depreciation_fixed",
        "depreciation_other",
        "amortization_intangible",
        "amortization_long_prepaid",
        "amortization_right_use",
    ):
        if col not in out.columns:
            out[col] = np.nan

    out["interest_bearing_debt"] = out[
        ["short_term_borrowing", "long_term_borrowing", "bonds_payable", "lease_liability"]
    ].fillna(0).sum(axis=1)
    out["depreciation_amortization"] = out[
        [
            "depreciation_fixed",
            "depreciation_other",
            "amortization_intangible",
            "amortization_long_prepaid",
            "amortization_right_use",
        ]
    ].fillna(0).sum(axis=1)
    out["accounts_receivable_total"] = out[
        ["accounts_receivable", "notes_receivable", "notes_accounts_receivable"]
    ].fillna(0).sum(axis=1)
    out["accounts_payable_total"] = out[
        ["accounts_payable", "notes_payable", "notes_accounts_payable"]
    ].fillna(0).sum(axis=1)
    if "operating_cashflow" not in out.columns:
        out["operating_cashflow"] = np.nan
    if "capex" not in out.columns:
        out["capex"] = np.nan
    out["free_cashflow"] = out["operating_cashflow"] - out["capex"].fillna(0)
    return out
