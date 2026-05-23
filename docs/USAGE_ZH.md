# A股财报分析助手使用指南

## 简介

`a-share-financial-analysis` 是一个独立、自包含的财报分析 Skill。它面向 A 股上市公司，完成结构化财报取数、三表勾稽、指标计算、同行比较、历史趋势、财务红旗扫描、估值速览和报告生成。

本项目仅供研究参考，不构成投资建议。

## 环境准备

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 快速开始

分析贵州茅台 2024 年三季报：

```bash
python3 src/main.py --code 600519 --period 2024Q3 --once --no-llm
```

分析某公司最新披露期：

```bash
python3 src/main.py --code 002142 --once --no-llm
```

同时输出 Markdown 报告和 JSON 摘要：

```bash
python3 src/main.py --code 600519 --period 2024Q3 --once --no-llm --output-format both
```

指定输出目录：

```bash
python3 src/main.py --code 600519 --period 2024Q3 --once --output-dir data/reports/demo
```

## 常用参数

| 参数 | 是否必填 | 说明 |
|:--|:--|:--|
| `--code` | 是 | 6 位 A 股代码，如 `600519`、`002142` |
| `--period` | 否 | 报告期，如 `2024Q3`、`2023A`；缺省使用最新披露期 |
| `--peers` | 否 | 手工指定同行代码，逗号分隔，如 `000858,000568` |
| `--depth` | 否 | `quick`、`standard`、`deep` |
| `--strict` | 否 | 勾稽出现关键异常时停止输出 |
| `--no-llm` | 否 | 禁用 LLM 润色，仅使用确定性代码生成报告 |
| `--output-format` | 否 | `md`、`json`、`both` |
| `--output-dir` | 否 | 自定义输出目录 |

## 数据源

默认数据源基于 AkShare：

- Eastmoney 三表结构化接口：资产负债表、利润表、现金流量表。
- Sina 三表接口：结构化备用源。
- 巨潮公告：PDF 兜底与公告溯源。
- Eastmoney 估值序列：PE(TTM)、PB、PS、PEG 和历史分位。
- 历史分红：近 12 个月已实施现金分红计算股息率。

生产部署建议准备 Tushare Pro 或交易所 XBRL 直连作为备用。

## 输出内容

Markdown 报告包括：

1. 数据来源与口径
2. 结论速览
3. 盈利能力与杜邦拆解
4. 营运、偿债、成长、现金流
5. 横向同行比较
6. 纵向趋势
7. 盈余质量与财务红旗
8. 估值速览
9. 综合研判

JSON 摘要适合下游系统消费，包含公司、报告期、勾稽结果、关键指标、同行分位、红旗清单、估值快照和运行元数据。

## 验证

运行单元测试：

```bash
python3 -m pytest
```

运行完整验证矩阵并生成测试报告：

```bash
python3 tools/run_validation.py
```

## 注意事项

- 银行业会自动屏蔽存货周转、现金转换周期、流动/速动比率、Altman Z-Score 等普通工商企业指标。
- PDF 兜底解析依赖公告 PDF 表格质量，需要人工抽样复核。
- 所有数值指标由代码计算，LLM 不参与算数。
- 报告不构成投资建议。

