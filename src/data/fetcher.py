"""结构化财报、估值、公告与分红数据抓取。

接口方向基于 AkShare 当前文档：
- Eastmoney 三表：stock_balance_sheet_by_report_em / stock_profit_sheet_by_report_em /
  stock_cash_flow_sheet_by_report_em，入参为 SH600519/SZ000001 形式，金额单位为元。
- Sina 三表：stock_financial_report_sina，入参为 sh600519/sz000001 形式。
- 巨潮公告：stock_zh_a_disclosure_report_cninfo，返回公告标题、时间和链接。
- 估值：stock_value_em，返回每日 PE/PB/PS/PEG、市值、股本等。

TODO: AkShare 封装的上游网页接口可能随东方财富/巨潮页面变化而变。生产部署建议
准备两个替代方案：1) Tushare Pro 财务报表接口；2) 交易所 XBRL/巨潮 webapi 直连。
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from data.mapping import add_derived_statement_fields, merge_statements, normalize_statement, period_to_report_date
from data.pdf_parser import parse_cninfo_pdf_tables


class DataSourceError(RuntimeError):
    """所有可用数据源均取数失败。"""


@dataclass
class CompanyBundle:
    """完整数据包，后续链路只消费该对象。"""

    code: str
    market_code: str
    period: str | None
    company_info: dict[str, Any]
    statements: dict[str, pd.DataFrame]
    merged: pd.DataFrame
    valuation: pd.DataFrame
    dividend: pd.DataFrame
    disclosures: pd.DataFrame
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def normalize_code(code: str, allow_short: bool = False) -> str:
    """只接受 6 位 A 股代码，去除交易所前缀。"""

    text = code.strip().upper().replace(".", "")
    for prefix in ("SH", "SZ", "BJ"):
        if text.startswith(prefix):
            text = text[2:]
    if allow_short and text.isdigit() and 1 <= len(text) < 6:
        text = text.zfill(6)
    if not (text.isdigit() and len(text) == 6):
        raise ValueError(f"股票代码格式错误: {code}，应为 600519/SH600519 等 6 位 A 股代码")
    return text


def market_prefix(code: str) -> str:
    """按 A 股代码规则推断交易所前缀。"""

    code = normalize_code(code)
    if code.startswith(("600", "601", "603", "605", "688", "689")):
        return "SH"
    if code.startswith(("430", "83", "87", "88", "92")):
        return "BJ"
    return "SZ"


def em_symbol(code: str) -> str:
    """东方财富接口股票代码。"""

    code = normalize_code(code)
    return f"{market_prefix(code)}{code}"


def sina_symbol(code: str) -> str:
    """新浪接口股票代码。"""

    return em_symbol(code).lower()


def _safe_float(value: Any) -> float:
    try:
        if value is None or pd.isna(value):
            return np.nan
        return float(value)
    except Exception:
        return np.nan


def infer_industry_profile(company_info: dict[str, Any], merged: pd.DataFrame | None = None) -> str:
    """推断粗粒度行业口径，用于屏蔽明显不适用的通用模型。"""

    text = " ".join(str(value) for value in company_info.values() if value is not None)
    if merged is not None and not merged.empty:
        for col in ("company_name", "report_type"):
            if col in merged.columns:
                text += " " + " ".join(str(x) for x in merged[col].dropna().head(5).tolist())
    if "银行" in text or "商业银行" in text:
        return "bank"
    return "general"


class FinancialDataFetcher:
    """取数协调器：缓存、结构化源、PDF 兜底、状态提示。"""

    def __init__(self, config: dict[str, Any], root: Path) -> None:
        self.config = config
        self.root = root
        cache_dir = config.get("data_sources", {}).get("cache", {}).get("dir", "data/cache")
        self.cache_dir = (root / cache_dir).resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def fetch_bundle(self, code: str, period: str | None = None, depth: str = "standard") -> CompanyBundle:
        """抓取完整分析所需数据。"""

        code = normalize_code(code)
        market_code = em_symbol(code)
        warnings: list[str] = []
        errors: list[str] = []
        target_date = period_to_report_date(period) if period else None

        company_info = self.fetch_company_info(code, warnings)
        warnings.extend(self.inspect_security_status(company_info))

        statements = self.fetch_structured_statements(code, warnings, errors)
        if not all(not frame.empty for frame in statements.values()):
            pdf_enabled = self.config["data_sources"].get("pdf_fallback", {}).get("enabled", True)
            if pdf_enabled:
                try:
                    pdf_statements = self.fetch_pdf_fallback(code, period, warnings)
                    statements = {**statements, **pdf_statements}
                except Exception as exc:
                    errors.append(f"PDF 兜底解析失败: {exc}")

        if not all(name in statements and not statements[name].empty for name in ("balance", "income", "cashflow")):
            raise DataSourceError("三表数据不完整，无法闭环分析: " + "; ".join(errors))

        merged = add_derived_statement_fields(
            merge_statements(statements["balance"], statements["income"], statements["cashflow"])
        )
        if merged.empty:
            raise DataSourceError("三表合并后为空")
        if not company_info.get("股票简称") and "company_name" in merged.columns:
            name_series = merged["company_name"].dropna()
            if not name_series.empty:
                company_info["股票简称"] = str(name_series.iloc[0])
        company_info["industry_profile"] = infer_industry_profile(company_info, merged)

        if target_date is not None and target_date not in set(merged["period_date"]):
            nearest = merged[merged["period_date"] <= target_date].head(1)
            if nearest.empty:
                raise DataSourceError(f"报告期 {period} 尚未披露或结构化源无数据")
            warnings.append(
                f"未找到精确报告期 {period}，后续报告使用最接近且已披露的 {nearest.iloc[0]['period_label']}"
            )

        valuation = self.fetch_valuation(code, warnings)
        dividend = self.fetch_dividend(code, valuation, warnings)
        disclosures = self.fetch_disclosures(code, warnings)

        return CompanyBundle(
            code=code,
            market_code=market_code,
            period=period,
            company_info=company_info,
            statements=statements,
            merged=merged,
            valuation=valuation,
            dividend=dividend,
            disclosures=disclosures,
            warnings=warnings,
            errors=errors,
        )

    def fetch_company_info(self, code: str, warnings: list[str]) -> dict[str, Any]:
        """获取公司名称、行业、上市时间、股本、市值等基础信息。"""

        try:
            df = self._cached_call("stock_individual_info_em", {"symbol": code})
            info = dict(zip(df["item"].astype(str), df["value"]))
            info["股票代码"] = code
            return info
        except Exception as exc:
            primary_error = exc
        if not self.config.get("data_sources", {}).get("company_info_fallback", False):
            warnings.append(f"个股信息获取失败: {primary_error}")
            return {"股票代码": code}
        try:
            df = self._cached_call("stock_info_a_code_name", {})
            code_col = "code" if "code" in df.columns else "代码"
            name_col = "name" if "name" in df.columns else "名称"
            matched = df[df[code_col].astype(str).str.zfill(6).eq(code)]
            if not matched.empty:
                return {"股票代码": code, "股票简称": str(matched.iloc[0][name_col]), "信息来源": "stock_info_a_code_name"}
        except Exception as fallback_exc:
            warnings.append(f"个股信息获取失败: {primary_error}; 备用简称接口失败: {fallback_exc}")
            return {"股票代码": code}
        warnings.append(f"个股信息获取失败: {primary_error}; 备用简称接口未匹配到 {code}")
        return {"股票代码": code}

    def inspect_security_status(self, info: dict[str, Any]) -> list[str]:
        """识别 ST、新股、停牌等需要在报告中提示的状态。"""

        warnings: list[str] = []
        name = str(info.get("股票简称", ""))
        if "ST" in name.upper() or "退" in name:
            warnings.append(f"证券简称为 {name}，存在 ST/退市整理等特殊状态，需要额外人工核实")
        listing = str(info.get("上市时间", ""))
        if listing and listing.isdigit() and len(listing) >= 8:
            listed_date = datetime.strptime(listing[:8], "%Y%m%d")
            if datetime.now() - listed_date < timedelta(days=365 * 3):
                warnings.append("上市未满 3 年，历史纵向比较样本不足")
        latest = info.get("最新")
        if "最新" in info and (latest in {"-", "--", None} or (isinstance(latest, float) and math.isnan(latest))):
            warnings.append("最新价缺失，可能停牌或行情接口未更新，估值需谨慎")
        return warnings

    def fetch_structured_statements(
        self, code: str, warnings: list[str], errors: list[str]
    ) -> dict[str, pd.DataFrame]:
        """优先从结构化源获取三表。"""

        statements: dict[str, pd.DataFrame] = {}
        primary = self.config["data_sources"].get("primary", "eastmoney")
        sources = [primary] + [s for s in ("eastmoney", "sina") if s != primary]
        for source in sources:
            if not self.config["data_sources"].get("structured", {}).get(source, False):
                continue
            try:
                statements = self._fetch_from_source(source, code)
                if all(not frame.empty for frame in statements.values()):
                    return statements
            except Exception as exc:
                errors.append(f"{source} 结构化取数失败: {exc}")
                warnings.append(f"{source} 结构化取数失败，尝试下一数据源")
        return statements

    def _fetch_from_source(self, source: str, code: str) -> dict[str, pd.DataFrame]:
        """从指定结构化源抓取并归一化三表。"""

        if source == "eastmoney":
            symbol = em_symbol(code)
            raw = {
                "balance": self._cached_call("stock_balance_sheet_by_report_em", {"symbol": symbol}),
                "income": self._cached_call("stock_profit_sheet_by_report_em", {"symbol": symbol}),
                "cashflow": self._cached_call("stock_cash_flow_sheet_by_report_em", {"symbol": symbol}),
            }
        elif source == "sina":
            symbol = sina_symbol(code)
            raw = {
                "balance": self._cached_call("stock_financial_report_sina", {"stock": symbol, "symbol": "资产负债表"}),
                "income": self._cached_call("stock_financial_report_sina", {"stock": symbol, "symbol": "利润表"}),
                "cashflow": self._cached_call("stock_financial_report_sina", {"stock": symbol, "symbol": "现金流量表"}),
            }
        else:
            raise ValueError(f"未知结构化源: {source}")

        return {name: normalize_statement(frame, name, source) for name, frame in raw.items()}

    def fetch_pdf_fallback(self, code: str, period: str | None, warnings: list[str]) -> dict[str, pd.DataFrame]:
        """巨潮公告 PDF 兜底，适合结构化源缺失时使用。"""

        disclosures = self.fetch_disclosures(code, warnings)
        if disclosures.empty:
            raise DataSourceError("巨潮无可用财务报告公告")
        period_date = period_to_report_date(period) if period else None
        return parse_cninfo_pdf_tables(
            disclosures=disclosures,
            code=code,
            target_date=period_date,
            root=self.root,
            config=self.config,
        )

    def fetch_valuation(self, code: str, warnings: list[str]) -> pd.DataFrame:
        """抓取每日估值序列，字段含 PE(TTM)/PB/PEG/PS/市值。"""

        try:
            df = self._cached_call("stock_value_em", {"symbol": code})
            if "数据日期" in df.columns:
                df["数据日期"] = pd.to_datetime(df["数据日期"])
            return df.sort_values("数据日期").reset_index(drop=True)
        except Exception as exc:
            warnings.append(f"估值数据获取失败: {exc}")
            return pd.DataFrame()

    def fetch_dividend(self, code: str, valuation: pd.DataFrame, warnings: list[str]) -> pd.DataFrame:
        """抓取历史分红，用于股息率速览。派息字段通常为每 10 股现金分红，单位元。"""

        try:
            df = self._cached_call("stock_history_dividend_detail", {"symbol": code, "indicator": "分红"})
            for col in ("公告日期", "除权除息日", "股权登记日"):
                if col in df.columns:
                    df[col] = pd.to_datetime(df[col], errors="coerce")
            return df
        except Exception as exc:
            warnings.append(f"分红数据获取失败: {exc}")
            return pd.DataFrame()

    def fetch_disclosures(self, code: str, warnings: list[str]) -> pd.DataFrame:
        """抓取近年巨潮财务报告公告，PDF 兜底和报告溯源使用。"""

        try:
            year = datetime.now().year
            df = self._cached_call(
                "stock_zh_a_disclosure_report_cninfo",
                {
                    "symbol": code,
                    "market": "沪深京",
                    "category": "",
                    "start_date": f"{year - 7}0101",
                    "end_date": f"{year}1231",
                },
            )
            return df
        except Exception as exc:
            warnings.append(f"巨潮公告列表获取失败: {exc}")
            return pd.DataFrame()

    def _cached_call(self, func_name: str, kwargs: dict[str, Any]) -> pd.DataFrame:
        """带 TTL 的 AkShare DataFrame 缓存。"""

        cache_enabled = self.config["data_sources"].get("cache", {}).get("enabled", True)
        key = func_name + "_" + "_".join(f"{k}-{v}" for k, v in sorted(kwargs.items()))
        safe_key = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in key)
        path = self.cache_dir / f"{safe_key}.csv"
        meta_path = self.cache_dir / f"{safe_key}.json"
        ttl = float(self.config["data_sources"].get("cache", {}).get("ttl_hours", 168))

        if cache_enabled and path.exists() and meta_path.exists():
            age_hours = (time.time() - path.stat().st_mtime) / 3600
            if age_hours <= ttl:
                return pd.read_csv(path)

        df = self._call_akshare(func_name, kwargs)
        if cache_enabled:
            df.to_csv(path, index=False)
            meta_path.write_text(
                json.dumps({"func": func_name, "kwargs": kwargs, "fetched_at": datetime.now().isoformat()}, ensure_ascii=False),
                encoding="utf-8",
            )
        return df

    def _call_akshare(self, func_name: str, kwargs: dict[str, Any]) -> pd.DataFrame:
        """执行 AkShare 调用，集中处理重试。"""

        import akshare as ak

        retry = int(self.config["data_sources"].get("request", {}).get("retry", 2))
        sleep_seconds = float(self.config["data_sources"].get("request", {}).get("sleep_seconds", 0.6))
        last_exc: Exception | None = None
        func = getattr(ak, func_name)
        for attempt in range(retry + 1):
            try:
                df = func(**kwargs)
                if not isinstance(df, pd.DataFrame) or df.empty:
                    raise DataSourceError(f"{func_name} 返回空数据")
                return df
            except Exception as exc:
                last_exc = exc
                if attempt < retry:
                    time.sleep(sleep_seconds * (attempt + 1))
        assert last_exc is not None
        raise last_exc


def latest_dividend_yield(dividend: pd.DataFrame, valuation: pd.DataFrame) -> float:
    """计算最近 12 个月现金股息率。

    分红数据中“派息”通常为每 10 股派现金额；股息率 = 近 12 个月每股派息 / 最新收盘价。
    """

    if dividend.empty or valuation.empty or "派息" not in dividend.columns:
        return np.nan
    latest_row = valuation.dropna(subset=["当日收盘价"]).tail(1)
    if latest_row.empty:
        return np.nan
    latest_price = _safe_float(latest_row.iloc[0]["当日收盘价"])
    if not latest_price or np.isnan(latest_price):
        return np.nan
    ref_date = pd.to_datetime(latest_row.iloc[0].get("数据日期", pd.Timestamp.today()))
    date_col = "除权除息日" if "除权除息日" in dividend.columns else "公告日期"
    div = dividend.copy()
    div[date_col] = pd.to_datetime(div[date_col], errors="coerce")
    if "进度" in div.columns:
        div = div[div["进度"].astype(str).str.contains("实施", na=False)]
    trailing = div[(div[date_col] <= ref_date) & (div[date_col] > ref_date - pd.Timedelta(days=370))]
    cash_per_10_shares = pd.to_numeric(trailing["派息"], errors="coerce").fillna(0).sum()
    return float(cash_per_10_shares / 10.0 / latest_price)
