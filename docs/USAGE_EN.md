# A-Share Financial Analysis Skill User Guide

## Overview

`a-share-financial-analysis` is a self-contained financial statement analysis Skill for China A-share listed companies. It fetches structured financial statements, reconciles the three core statements, calculates financial ratios, compares peers and historical trends, scans forensic red flags, adds a valuation snapshot, and generates research reports.

This project is for research only and does not constitute investment advice.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Quick Start

Analyze Kweichow Moutai's 2024 Q3 report:

```bash
python3 src/main.py --code 600519 --period 2024Q3 --once --no-llm
```

Analyze the latest disclosed period for a company:

```bash
python3 src/main.py --code 002142 --once --no-llm
```

Generate both Markdown and machine-readable JSON:

```bash
python3 src/main.py --code 600519 --period 2024Q3 --once --no-llm --output-format both
```

Use a custom output directory:

```bash
python3 src/main.py --code 600519 --period 2024Q3 --once --output-dir data/reports/demo
```

## CLI Options

| Option | Required | Description |
|:--|:--|:--|
| `--code` | Yes | Six-digit A-share ticker, for example `600519` or `002142` |
| `--period` | No | Reporting period, for example `2024Q3` or `2023A`; defaults to the latest disclosed period |
| `--peers` | No | Manually specified peer tickers separated by commas, for example `000858,000568` |
| `--depth` | No | `quick`, `standard`, or `deep` |
| `--strict` | No | Stop when critical reconciliation failures are detected |
| `--no-llm` | No | Disable LLM polishing and generate reports deterministically |
| `--output-format` | No | `md`, `json`, or `both` |
| `--output-dir` | No | Custom output directory |

## Data Sources

The default implementation uses AkShare wrappers:

- Eastmoney structured financial statements: balance sheet, income statement, and cash flow statement.
- Sina financial statement endpoints as a structured fallback.
- CNINFO announcements for PDF fallback and source tracing.
- Eastmoney valuation history for PE(TTM), PB, PS, PEG, and five-year percentiles.
- Historical dividends for trailing implemented cash dividend yield.

For production deployments, consider adding Tushare Pro or exchange/XBRL direct feeds as additional fallbacks.

## Outputs

The Markdown report includes:

1. Data sources and accounting scope
2. TL;DR conclusion
3. Profitability and DuPont decomposition
4. Operating efficiency, solvency, growth, and cash flow
5. Peer comparison
6. Historical trend analysis
7. Earnings quality and forensic red flags
8. Valuation snapshot
9. Integrated financial judgment

The JSON summary is designed for downstream systems. It includes company metadata, actual reporting period, reconciliation status, key metrics, peer percentiles, red flags, valuation snapshot, and run metadata.

## Validation

Run unit tests:

```bash
python3 -m pytest
```

Run the full validation matrix and generate a test report:

```bash
python3 tools/run_validation.py
```

## Notes

- Bank analysis automatically suppresses generic industrial metrics such as inventory turnover, cash conversion cycle, current/quick ratio, and Altman Z-Score.
- PDF fallback parsing depends on PDF table quality and should be manually sampled.
- Numeric metrics are calculated by deterministic code; LLMs are not used for arithmetic.
- Reports are not investment advice.

