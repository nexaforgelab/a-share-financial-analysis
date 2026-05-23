"""PDF 兜底解析。

PDF 解析只在结构化源缺失时启用。策略：
1. 从巨潮公告列表筛选年报/季报/半年报标题；
2. 下载公告链接，若链接为详情页则从 HTML 中提取 PDF URL；
3. 用 pdfplumber 抽取表格，按科目映射表识别三表行；
4. 仅返回能被明确识别的标准字段，并标注 source=cninfo_pdf。

TODO: 巨潮公告详情页结构不稳定。候选替代方案：
1. 直接调用 cninfo disclosure 接口拿 adjunctUrl 后拼接 static.cninfo.com.cn；
2. 使用 Eastmoney stock_individual_notice_report 的财报公告 URL，再解析 PDF 附件。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from data.mapping import FIELD_BY_STATEMENT, compact_column_name, normalize_statement, parse_report_date


REPORT_KEYWORDS = ("年度报告", "年报", "第一季度报告", "半年度报告", "第三季度报告", "季报")


def parse_cninfo_pdf_tables(
    disclosures: pd.DataFrame,
    code: str,
    target_date: pd.Timestamp | None,
    root: Path,
    config: dict[str, Any],
) -> dict[str, pd.DataFrame]:
    """从巨潮公告 PDF 中兜底解析三表。"""

    candidates = _select_report_disclosures(disclosures, target_date)
    if candidates.empty:
        raise RuntimeError("公告列表中未找到可疑财报 PDF")

    max_reports = int(config.get("data_sources", {}).get("pdf_fallback", {}).get("max_reports_to_try", 3))
    errors: list[str] = []
    for _, row in candidates.head(max_reports).iterrows():
        try:
            pdf_path = _download_pdf(row, code, root)
            parsed = _extract_standard_rows(pdf_path, target_date)
            if all(name in parsed and not parsed[name].empty for name in ("balance", "income", "cashflow")):
                return parsed
        except Exception as exc:
            errors.append(str(exc))
    raise RuntimeError("PDF 兜底未能抽取完整三表: " + "; ".join(errors))


def _select_report_disclosures(disclosures: pd.DataFrame, target_date: pd.Timestamp | None) -> pd.DataFrame:
    title_col = "公告标题" if "公告标题" in disclosures.columns else "标题"
    if title_col not in disclosures.columns:
        return pd.DataFrame()
    df = disclosures.copy()
    df = df[df[title_col].astype(str).str.contains("|".join(REPORT_KEYWORDS), na=False)]
    if "公告时间" in df.columns:
        df["公告时间"] = pd.to_datetime(df["公告时间"], errors="coerce")
        df = df.sort_values("公告时间", ascending=False)
    if target_date is not None:
        year = str(target_date.year)
        df_year = df[df[title_col].astype(str).str.contains(year, na=False)]
        if not df_year.empty:
            return df_year
    return df


def _download_pdf(row: pd.Series, code: str, root: Path) -> Path:
    url = str(row.get("公告链接") or row.get("网址") or "")
    if not url:
        raise RuntimeError("公告行缺少链接字段")
    cache_dir = root / "data" / "cache" / "pdf"
    cache_dir.mkdir(parents=True, exist_ok=True)
    response = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()
    content_type = response.headers.get("content-type", "")
    content = response.content
    if "pdf" not in content_type.lower() and not content.startswith(b"%PDF"):
        html = response.text
        match = re.search(r"https?://[^\"']+?\.pdf", html, flags=re.IGNORECASE)
        if not match:
            match = re.search(r"(/new/disclosure/detail\?[^\"']+|/finalpage/[^\"']+?\.PDF)", html, flags=re.IGNORECASE)
        if not match:
            raise RuntimeError("公告详情页未发现 PDF 链接")
        pdf_url = match.group(0)
        if pdf_url.startswith("/"):
            pdf_url = "http://www.cninfo.com.cn" + pdf_url
        response = requests.get(pdf_url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        content = response.content
    title = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5._-]+", "_", str(row.get("公告标题", "report")))[:80]
    path = cache_dir / f"{code}_{title}.pdf"
    path.write_bytes(content)
    return path


def _extract_standard_rows(pdf_path: Path, target_date: pd.Timestamp | None) -> dict[str, pd.DataFrame]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError("缺少 pdfplumber，请先 pip install -r requirements.txt") from exc

    rows: list[list[str]] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables() or []
            for table in tables:
                for raw_row in table:
                    clean = ["" if cell is None else str(cell).replace("\n", "").strip() for cell in raw_row]
                    if any(clean):
                        rows.append(clean)

    if not rows:
        raise RuntimeError(f"PDF 未抽取到表格: {pdf_path.name}")

    return _rows_to_statements(rows, target_date)


def _rows_to_statements(rows: list[list[str]], target_date: pd.Timestamp | None) -> dict[str, pd.DataFrame]:
    alias_to_field: dict[str, tuple[str, str]] = {}
    for statement, specs in FIELD_BY_STATEMENT.items():
        for spec in specs:
            for alias in spec.aliases + (spec.cn_name,):
                alias_to_field[compact_column_name(alias).upper()] = (statement, spec.name)

    current_dates = _infer_dates(rows, target_date)
    if not current_dates:
        current_dates = [target_date or pd.Timestamp.today().normalize()]

    values: dict[str, dict[str, object]] = {
        "balance": {"REPORT_DATE": current_dates[0]},
        "income": {"REPORT_DATE": current_dates[0]},
        "cashflow": {"REPORT_DATE": current_dates[0]},
    }
    for row in rows:
        if not row:
            continue
        key = compact_column_name(row[0]).upper()
        if key not in alias_to_field:
            continue
        statement, field = alias_to_field[key]
        number = _pick_numeric_cell(row[1:])
        if number is not None:
            values[statement][field] = number

    output: dict[str, pd.DataFrame] = {}
    for statement, payload in values.items():
        if len(payload) <= 1:
            output[statement] = pd.DataFrame()
        else:
            raw = pd.DataFrame([payload])
            output[statement] = normalize_statement(raw, statement, "cninfo_pdf")
    return output


def _infer_dates(rows: list[list[str]], target_date: pd.Timestamp | None) -> list[pd.Timestamp]:
    if target_date is not None:
        return [target_date]
    dates: list[pd.Timestamp] = []
    for row in rows[:50]:
        for cell in row:
            dt = parse_report_date(cell)
            if not pd.isna(dt):
                dates.append(dt)
    return dates[:1]


def _pick_numeric_cell(cells: list[str]) -> str | None:
    for cell in cells:
        text = str(cell).strip()
        if re.search(r"-?\(?\d[\d,]*(\.\d+)?\)?", text):
            return text
    return None
