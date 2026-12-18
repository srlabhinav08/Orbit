# ORBIT Metric Catalogue — Initial Foundation

Every metric's info panel must answer:
1. What does this measure in ordinary language?
2. How is it calculated? Show the formula and exact input values.
3. When is comparison with competitors meaningful?
4. How has it changed over time?
5. What can make the metric misleading?

All formulas below are conventions, not one-size-fits-all accounting rules. The implementation must disclose the chosen definition and handle unavailable inputs.

## Growth

| Metric | Initial formula | Key caveats |
|---|---|---|
| Revenue growth | (Current revenue / comparable prior revenue) - 1 | Compare matching periods and accounting basis. |
| Revenue CAGR | (Ending revenue / Beginning revenue)^(1 / years) - 1 | Requires positive comparable endpoints. |
| Operating-profit growth | (Current operating profit / prior operating profit) - 1 | Can be misleading with negative or near-zero base. |
| EPS growth | (Current EPS / prior EPS) - 1 | Share issues, splits, and negative EPS require special treatment. |

## Profitability

| Metric | Initial formula | Key caveats |
|---|---|---|
| Gross margin | Gross profit / revenue | Gross profit definition varies by industry and company. |
| EBITDA margin | EBITDA / revenue | EBITDA is not cash flow; disclose treatment of other income and exceptional items. |
| Operating margin | Operating profit / revenue | Define operating profit consistently; do not substitute net margin. |
| Net profit margin | Profit after tax / revenue | Separate continuing operations and exceptional items where possible. |
| ROA | Profit measure / average total assets | State whether numerator is PAT or EBIT. |
| ROE | PAT attributable to owners / average equity attributable to owners | Negative or tiny equity makes interpretation unstable. |
| ROCE | EBIT / average capital employed | Publish exact capital-employed convention; average opening and closing balances when available. |

## Liquidity

| Metric | Initial formula | Key caveats |
|---|---|---|
| Current ratio | Current assets / current liabilities | Industry and business model matter. |
| Quick ratio | (Current assets - inventory - prepayments where identified) / current liabilities | Mapping may differ by issuer. |
| Cash ratio | Cash and cash equivalents / current liabilities | Distinguish restricted cash and other bank balances. |

## Solvency and obligations

| Metric | Initial formula | Key caveats |
|---|---|---|
| Debt/equity | Defined borrowings / equity | Show lease liabilities separately and disclose whether included. |
| Net debt | Borrowings - eligible cash and cash equivalents | Negative net debt means net cash; do not deduct restricted cash without justification. |
| Interest coverage | EBIT / finance costs | Finance costs may include non-interest items. |
| Net debt/EBITDA | Net debt / EBITDA | Not meaningful with negative or very small EBITDA. |
| Lease-adjusted leverage | Debt plus lease liabilities / defined earnings or capital measure | Keep separate from conventional debt leverage. |

## Efficiency and working capital

| Metric | Initial formula | Key caveats |
|---|---|---|
| Asset turnover | Revenue / average total assets | Use consistent revenue and asset scope. |
| Inventory days | Average inventory / cost of goods sold * days | Not suitable for many service businesses. |
| Receivable days | Average trade receivables / revenue * days | State whether revenue includes taxes and use a consistent denominator. |
| Payable days | Average trade payables / relevant purchases or cost base * days | Denominator selection must be disclosed. |
| Cash-conversion cycle | Inventory days + receivable days - payable days | Not meaningful for all business models. |

## Cash flow quality

| Metric | Initial formula | Key caveats |
|---|---|---|
| Operating cash flow | Reported net cash from operating activities | Preserve reported period and sign. |
| Free cash flow | Operating cash flow - capital expenditure | Define which capex line items are included. |
| Cash conversion | Operating cash flow / PAT | Not meaningful with zero or negative PAT; assess across multiple periods. |
| Accrual-style gap | PAT - operating cash flow | Interpret across time; working-capital changes can cause temporary gaps. |

## Valuation (requires date-aligned market data)

| Metric | Initial formula | Key caveats |
|---|---|---|
| P/E | Price per share / trailing EPS, or market cap / trailing attributable earnings | Match price date, share count, EPS period and diluted/basic definition. |
| P/B | Market cap / equity attributable to owners | Less informative for some asset-light or loss-making businesses. |
| P/S | Market cap / trailing revenue | Does not account for differing margins. |
| EV/EBITDA | Enterprise value / trailing EBITDA | Define enterprise value components and use aligned dates and scope. |
| Dividend yield | Dividend per share over stated period / price per share | Distinguish declared, paid, interim and special dividends. |

## Comparability rules

- Always label numerator and denominator periods.
- Use average balance-sheet values for return and turnover ratios when possible.
- Do not compare financial companies with non-financial companies using generic leverage or working-capital ratios.
- For banks and insurers, create sector-specific metrics rather than forcing industrial-company formulas.
- Show peer median and range only when the peer set is defined and the data coverage is comparable.
- Explain when a metric is not meaningful instead of emitting a misleading number.
