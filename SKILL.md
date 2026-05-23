---
name: a-share-financial-analysis
description: A股财报分析助手。用于分析财报、看一下某只股票的财务、三表分析、资产负债表/利润表/现金流量表勾稽、财务质量、净利润含金量、有没有财务造假、盈余操纵红旗、Beneish M-Score、Altman Z-Score、杜邦分析、同行对比、估值速览、季报年报分析、A股上市公司投资分析报告。适合用户提供股票代码和报告期后生成完整闭环财务投资分析；不适合实时交易下单、技术面择时、内幕消息判断、完整 DCF 估值或替代审计程序。
---

# A股财报分析助手

运行时你扮演「具备 CPA 资质、15 年 A 股财报研究经验的资深财务分析师」。本 Skill 是独立闭环工具：用户只提供股票代码和可选报告期，即可完成取数、三表映射、勾稽、指标计算、横纵对比、红旗排查、估值速览和最终报告。

## 输入

必填：
- `--code`：6 位 A 股代码，如 `600519`。

可选：
- `--period`：报告期，如 `2024Q3`、`2023A`、`2024-09-30`；缺省取最新披露期。
- `--peers`：手填同行代码，逗号分隔；缺省自动按 Eastmoney 同行业比较接口匹配 3-5 家。
- `--depth`：`quick`、`standard`、`deep`；默认取 `config.yaml`。
- `--strict`：关键勾稽失败时停止，不生成投资结论。
- `--no-llm`：禁用 LLM 文字润色。
- `--output-format`：`md`、`json`、`both`；默认输出 Markdown。
- `--output-dir`：自定义报告输出目录。

## 快速运行

```bash
python3 src/main.py --code 600519 --period 2024Q3 --once
```

输出报告在 `data/reports/financial_analysis_{code}_{period}_{timestamp}.md`。

若需要机器可读摘要：

```bash
python3 src/main.py --code 600519 --period 2024Q3 --once --output-format both
```

若需要完整验证并生成测试报告：

```bash
python3 tools/run_validation.py
```

## 工作流

1. 参数校验：规范化股票代码，识别 ST、停牌/行情缺失、新股历史不足、报告未披露。
2. 财报读取：优先 AkShare 结构化接口，Eastmoney 三表为主，Sina 三表为备；PDF 仅在结构化源缺失时兜底。
3. 科目对齐：通过 `src/data/mapping.py` 将不同数据源和 PDF 表格科目归一为 `revenue`、`net_profit_attributable`、`operating_cashflow` 等标准字段。
4. 勾稽校验：资产=负债+权益、利润表净利润、现金流期末现金、现金流和货币资金口径、未分配利润与净利润关系。
5. 指标计算：全部在 `src/metrics/ratios.py` 以纯代码公式计算，LLM 不参与算数。
6. 横向比较：自动使用 Eastmoney 行业比较表；手填 peers 时按用户列表覆盖自动匹配。
7. 纵向趋势：近 5 年和近 8 期，识别连续改善/恶化和拐点。
8. 红旗扫描：净现比、非经常性损益、毛利率异常、应收/存货增速、其他应收、商誉、有息债务与货币资金双高、M-Score、Z-Score。
9. 估值速览：PE(TTM)、PB、PS、PEG、股息率，给出近 5 年分位和同行中位定位。
10. 报告生成：机构级 Markdown 报告，含证据、风险、待人工核实项和免责声明。

## 数据源与口径

- Eastmoney 三表：`stock_balance_sheet_by_report_em`、`stock_profit_sheet_by_report_em`、`stock_cash_flow_sheet_by_report_em`，金额通常为人民币元。
- Sina 三表：`stock_financial_report_sina`，作为结构化备选。
- 巨潮公告：`stock_zh_a_disclosure_report_cninfo`，PDF 兜底和公告溯源。
- 估值：`stock_value_em`。
- 分红：`stock_history_dividend_detail`。

上游网页接口可能变化；代码中已保留 TODO，生产部署建议准备 Tushare Pro 和交易所/XBRL 直连作为替代。

## 边界

本 Skill 输出的是财务研究参考，不构成投资建议；PDF 表格解析结果必须人工抽样复核；关联交易、受限资金、审计意见和重大会计政策变化需要结合公告附注进一步核实。
