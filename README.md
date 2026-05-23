# A-Share Financial Analysis Skill / A股财报分析助手

[中文使用指南](docs/USAGE_ZH.md) | [English User Guide](docs/USAGE_EN.md)

`a-share-financial-analysis` is a self-contained OpenClaw / Hermes Skill for China A-share financial statement analysis.

`a-share-financial-analysis` 是一个独立、自包含的 OpenClaw / Hermes Skill，用于 A 股上市公司财报分析。

## What It Does / 功能

- Fetches structured financial statements first, with PDF parsing as fallback.
- Normalizes balance sheet, income statement, and cash flow statement items.
- Runs reconciliation checks across and within statements.
- Calculates profitability, operating efficiency, solvency, growth, cash flow, per-share, DuPont, forensic, and valuation metrics.
- Compares historical trends and industry peers.
- Scans earnings quality and forensic red flags.
- Generates Markdown reports and machine-readable JSON summaries.

---

- 优先读取结构化财报，PDF 仅作为兜底。
- 统一映射资产负债表、利润表、现金流量表科目。
- 执行表内和跨表勾稽校验。
- 计算盈利、营运、偿债、成长、现金流、每股指标、杜邦、红旗和估值指标。
- 支持历史趋势和同行比较。
- 扫描盈余质量与财务造假红旗。
- 输出 Markdown 报告和机器可读 JSON 摘要。

## Quick Start / 快速开始

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 src/main.py --code 600519 --period 2024Q3 --once --no-llm --output-format both
```

Outputs are written to `data/reports/` by default.

默认输出目录为 `data/reports/`。

## Example Commands / 示例命令

Analyze the latest disclosed period:

分析最新披露期：

```bash
python3 src/main.py --code 002142 --once --no-llm
```

Specify peers:

指定同行：

```bash
python3 src/main.py --code 600519 --period 2024Q3 --peers 000858,000568 --once --no-llm
```

Run validation:

运行验证：

```bash
python3 -m pytest
python3 tools/run_validation.py
```

## Project Structure / 工程结构

```text
a-share-financial-analysis/
  SKILL.md
  config.yaml
  requirements.txt
  src/
    data/
    validate/
    metrics/
    compare/
    forensics/
    report/
    main.py
  tests/
  tools/
  docs/
  data/
    cache/
    reports/
```

## Data Sources / 数据源

The default implementation uses AkShare wrappers for Eastmoney, Sina, CNINFO, valuation, and dividend data. Because upstream web APIs can change, production deployments should consider Tushare Pro or exchange/XBRL feeds as additional fallbacks.

默认实现基于 AkShare 封装的东方财富、新浪、巨潮、估值和分红接口。网页接口可能变化，生产部署建议加入 Tushare Pro 或交易所/XBRL 直连接口作为备用。

## License / 开源协议

Apache License 2.0. See [LICENSE](LICENSE).

Apache License 2.0，详见 [LICENSE](LICENSE)。

## Disclaimer / 免责声明

This project is for financial research automation only. Generated reports are not investment advice. Official company disclosures and manual review should take precedence.

本项目仅用于财务研究自动化，生成报告不构成投资建议。正式结论应以公司公告、审计报告、交易所披露和人工复核为准。
