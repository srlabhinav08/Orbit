"""ORBIT's plain-English glossary for tappable data points.

Every metric shown on the screen can be tapped: this module returns
  * what it means in simple words,
  * how it is calculated,
  * the rule of thumb for "good or bad" and a 0-100 health score *,
  * the industry median from the user's own stored same-sector peers
    (or an honest "not available yet" — never a guessed number).

* The 0-100 score is a transparent linear scale between the ``bands`` below;
  it is a reading aid, not a recommendation.
"""

# direction: "up" = higher is better, "down" = lower is better, "context" = no good/bad rule.
# bands:
#   "up"   -> [poor, ok, good, excellent] (score 0 at poor, 100 at excellent)
#   "down" -> [excellent, good, ok, poor]  (score 100 at excellent or lower, 0 at poor or higher)
# metric: key in the peer table used for the industry median (None = not available).

TERMS = {
    # ---------------- growth ----------------
    "cagr": {
        "title": "CAGR — compound annual growth rate",
        "definition": "The steady yearly speed a number would need to grow at to get from its starting value to today's value, as if it grew by the same % every single year. A 3-year revenue CAGR of 12% means revenue grew as if it rose 12% each year for three years.",
        "formula": "(ending value ÷ starting value) ^ (1 ÷ years) − 1",
        "guide": "Rough rule for company revenue: under ~5% is slow, 8–12% is decent, above ~15% is strong. It only makes sense when both the starting and ending numbers are positive.",
        "direction": "up", "bands": [0, 6, 12, 20], "unit": "%", "metric": None,
    },
    "rev_cagr": {
        "title": "Revenue CAGR",
        "definition": "How fast sales grew per year, on average, between the first and the latest stored statement period.",
        "formula": "(latest revenue ÷ first stored revenue) ^ (1 ÷ years) − 1",
        "guide": "Rough rule: under ~5% is slow, 8–12% is decent, above ~15% is strong — but compare within the same industry, because some sectors grow faster than others.",
        "direction": "up", "bands": [0, 6, 12, 20], "unit": "%", "metric": None,
    },
    "pat_cagr": {
        "title": "Profit (PAT) CAGR",
        "definition": "How fast net profit (profit after tax) grew per year, on average, across the stored statement periods.",
        "formula": "(latest net profit ÷ first stored net profit) ^ (1 ÷ years) − 1",
        "guide": "Profit growing at least as fast as revenue (10%+) is a good sign. Very high numbers (40%+) rarely last — check whether they came from a one-off gain. Shown only when profit is positive at both ends.",
        "direction": "up", "bands": [0, 8, 15, 25], "unit": "%", "metric": None,
    },
    "growth_1y": {
        "title": "1Y (TTM) growth",
        "definition": "How much revenue and profit grew in the last twelve months compared with the twelve months before that. TTM = trailing twelve months = the last 4 quarters added together.",
        "formula": "(TTM now ÷ TTM a year ago) − 1, using the last 4 quarters vs the 4 before them",
        "guide": "Rough rule: mid-single digits is steady, 10%+ is strong, negative means shrinking. One bad quarter can swing this — look at the trend too.",
        "direction": "up", "bands": [-10, 3, 10, 20], "unit": "%", "metric": None,
    },
    "ttm": {
        "title": "TTM — trailing twelve months",
        "definition": "The most recent 12 months of a company's numbers, made by adding up the last four quarters. It smooths out seasonal ups and downs.",
        "formula": "Last 4 quarters' values added together (or the latest yearly statement if quarterly data is missing)",
        "guide": "Not a good/bad measure on its own — it is simply the time window used by ratios like P/E and ROE.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "yoy": {
        "title": "YoY — year on year",
        "definition": "A comparison of this period with the same period one year earlier. Comparing the same quarter avoids seasonal distortion.",
        "formula": "(this period ÷ same period last year) − 1",
        "guide": "Not a good/bad measure on its own — it is the comparison method. Positive = grew, negative = shrank.",
        "direction": "context", "bands": None, "unit": "%", "metric": None,
    },
    "revenue_yoy": {
        "title": "Revenue YoY",
        "definition": "How much revenue grew compared with the same period one year earlier.",
        "formula": "Latest period revenue ÷ same period last year − 1",
        "guide": "Rough rule: under ~5% is slow, 8–12% is decent, above ~15% is strong.",
        "direction": "up", "bands": [-5, 5, 12, 20], "unit": "%", "metric": None,
    },

    # ---------------- size & valuation ----------------
    "mcap": {
        "title": "Market capitalisation (Mkt Cap)",
        "definition": "What the whole company is worth on the stock market right now: the share price multiplied by the number of shares that exist.",
        "formula": "Latest close × shares outstanding",
        "guide": "Not good or bad by itself — it tells you the company's size. Larger companies are usually steadier; smaller ones can move much faster in both directions.",
        "direction": "context", "bands": None, "unit": "₹ Cr", "metric": None,
    },
    "pe": {
        "title": "P/E ratio (price to earnings)",
        "definition": "How many years of today's profit you are paying for the whole company. A P/E of 25 means you pay ₹25 for every ₹1 of yearly profit — investors are paying up because they expect profit to grow.",
        "formula": "Market cap ÷ last 12 months' net profit (TTM)",
        "guide": "Rough rule: under ~15 is cheap-ish, 15–30 is average, above ~40 is expensive — but only when compared with the same industry, because fast-growing sectors usually trade higher. Shown only when profit is positive.",
        "direction": "down", "bands": [12, 22, 35, 55], "unit": "x", "metric": "pe",
    },
    "pb": {
        "title": "P/B ratio (price to book)",
        "definition": "How much you are paying compared with the company's accounting net worth (its book value). P/B of 3 means the market values the company at three times what its books say it owns.",
        "formula": "Market cap ÷ shareholders' equity",
        "guide": "Rough rule: under ~1.5 is cheap-ish, 1.5–4 is typical, above ~6 is expensive. Asset-light businesses (software, services) naturally trade much higher than banks or factories — compare within the industry.",
        "direction": "down", "bands": [1.5, 3.5, 6, 10], "unit": "x", "metric": "pb",
    },
    "industry_pe": {
        "title": "Industry P/E",
        "definition": "The median P/E of other companies in the same sector, from the same-sector stocks you have stored statements for.",
        "formula": "Median P/E of same-sector peers with stored statements and a positive profit",
        "guide": "Compare it with this stock's P/E. A P/E well above the industry median means you are paying more than peers — it may be justified by faster growth, or it may be expensive. It needs at least two same-sector peers with stored data, otherwise ORBIT shows “—”.",
        "direction": "context", "bands": None, "unit": "x", "metric": "pe",
    },
    "eps": {
        "title": "EPS — earnings per share",
        "definition": "How much profit each single share earned over the last 12 months. If you own one share, it is your slice of the profit.",
        "formula": "Last 12 months' net profit (TTM) ÷ shares outstanding",
        "guide": "Higher is better and rising EPS is a positive sign; a negative EPS means losses. On its own it mostly matters next to the share price (that is the P/E).",
        "direction": "up", "bands": [0, 5, 20, 50], "unit": "₹", "metric": "eps",
    },
    "book_value": {
        "title": "Book value per share",
        "definition": "The company's accounting net worth (shareholders' equity) divided by the number of shares — the value of what shareholders own on the books per share.",
        "formula": "Shareholders' equity ÷ shares outstanding",
        "guide": "Not good or bad by itself: compare with the share price (price below book value can mean cheap, or that the business is weak).",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "face_value": {
        "title": "Face value",
        "definition": "The original nominal value printed on the share certificate (usually ₹1, ₹2, ₹10). It is an accounting reference, not what the share is worth today.",
        "formula": "From the company's listed share record (GitHub Indian-market directory)",
        "guide": "Not good or bad — it only matters for dividends (which are quoted per share) and for splits/bonuses.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "div_yield": {
        "title": "Dividend yield",
        "definition": "The cash dividend you would earn in a year as a percentage of today's share price. A 2% yield means ₹2 of dividend for every ₹100 invested.",
        "formula": "Dividends paid over the last 365 days ÷ latest close × 100",
        "guide": "Rough rule: 0–1% is low (often fast-growing companies that reinvest), 1.5–4% is a healthy income, very high (8%+) can be a warning sign that the payout is not sustainable.",
        "direction": "up", "bands": [0, 1, 3, 5], "unit": "%", "metric": None,
    },
    "shares": {
        "title": "Shares outstanding",
        "definition": "The total number of the company's shares currently in existence. Every share is an equal slice of ownership.",
        "formula": "From the latest stored statement",
        "guide": "Not good or bad by itself — it is the denominator for per-share numbers (EPS, book value). Shares rising a lot over time means dilution; a falling count means buybacks.",
        "direction": "context", "bands": None, "unit": "mn", "metric": None,
    },

    # ---------------- income statement ----------------
    "revenue": {
        "title": "Revenue (sales)",
        "definition": "The total money the company earned from selling its goods or services in the period, before any costs are taken out.",
        "formula": "As reported in the statement (₹ crore). Peer comparison uses the median of same-sector companies' latest revenue.",
        "guide": "Bigger and growing is generally better, but do not compare a factory with a software firm. What matters more is whether revenue is growing and whether profit keeps up.",
        "direction": "up", "bands": [-5, 5, 12, 20], "unit": "₹ Cr", "metric": "revenue", "metric_unit": "₹ Cr",
    },
    "operating_profit": {
        "title": "Operating profit (EBIT)",
        "definition": "The profit left after running the business's day-to-day operations, before interest on debt and taxes. It shows whether the core business itself makes money.",
        "formula": "Revenue − operating expenses (as reported)",
        "guide": "Higher is better, and rising faster than revenue means the business is getting more efficient. Banks have no such line, so it stays blank for banks.",
        "direction": "context", "bands": None, "unit": "₹ Cr", "metric": "operating_profit",
    },
    "net_profit": {
        "title": "Net profit (PAT)",
        "definition": "The profit that finally belongs to the shareholders after every cost, interest and tax is paid. 'PAT' stands for profit after tax.",
        "formula": "As reported in the statement",
        "guide": "Positive is good, growing is better. A negative number is a loss. One bad quarter can come from a one-off charge, so check whether it repeats.",
        "direction": "up", "bands": [0, 5, 15, 25], "unit": "₹ Cr", "metric": "net_profit",
    },
    "opm": {
        "title": "Operating margin",
        "definition": "For every ₹100 of sales, how many rupees are left as operating profit — how efficient the core business is.",
        "formula": "Operating profit ÷ revenue × 100",
        "guide": "Higher is better. Rough rule: below 8% is thin, 10–20% is decent, above 20% is strong — but normal differs a lot by industry (software is high, trading is low), so compare with the industry median.",
        "direction": "up", "bands": [5, 12, 20, 30], "unit": "%", "metric": "operating_margin_pct",
    },
    "npm": {
        "title": "Net profit margin",
        "definition": "For every ₹100 of sales, how many rupees end up as final profit after all costs, interest and tax.",
        "formula": "Net profit ÷ revenue × 100",
        "guide": "Higher is better. Rough rule: under ~3% is thin, 5–10% is okay, above ~15% is strong; banks and lenders run much higher margins than manufacturers.",
        "direction": "up", "bands": [2, 6, 12, 20], "unit": "%", "metric": "net_margin_pct",
    },

    # ---------------- balance sheet & returns ----------------
    "total_debt": {
        "title": "Total debt",
        "definition": "All the money the company has borrowed and still has to pay back (loans, bonds, etc.).",
        "formula": "As reported in the balance sheet",
        "guide": "Lower is generally safer. Debt is not automatically bad when it is used to build growth — the question is whether profit can comfortably cover it.",
        "direction": "down", "bands": [0, 0.3, 1, 2], "unit": "₹ Cr", "metric": None,
    },
    "equity": {
        "title": "Shareholders' equity",
        "definition": "What the company owns minus what it owes — the accounting net worth that belongs to shareholders.",
        "formula": "Total assets − total liabilities (as reported)",
        "guide": "Higher equity means a bigger cushion. What matters most is how much profit it produces (that is ROE) and how much debt sits against it (D/E).",
        "direction": "context", "bands": None, "unit": "₹ Cr", "metric": None,
    },
    "total_assets": {
        "title": "Total assets",
        "definition": "Everything the company owns: cash, factories, equipment, inventory, money customers owe it, and so on.",
        "formula": "As reported in the balance sheet",
        "guide": "Not good or bad alone — compare with what it earns (return on assets) and with the debt used to buy them.",
        "direction": "context", "bands": None, "unit": "₹ Cr", "metric": None,
    },
    "capital_employed": {
        "title": "Capital employed",
        "definition": "The total money put to work in the business: total assets minus short-term liabilities (like money owed to suppliers).",
        "formula": "Total assets − current liabilities",
        "guide": "Not good or bad alone — the useful question is how much operating profit it produces (that is ROCE).",
        "direction": "context", "bands": None, "unit": "₹ Cr", "metric": None,
    },
    "ocf": {
        "title": "Operating cash flow",
        "definition": "The real cash that came into the business from its day-to-day operations during the period — money actually collected, not accounting profit.",
        "formula": "As reported in the cash-flow statement",
        "guide": "Positive is good, and ideally close to or above net profit (see Cash backing). Repeatedly negative operating cash flow while reporting profits is a warning sign.",
        "direction": "context", "bands": None, "unit": "₹ Cr", "metric": None,
    },
    "ocf_pat": {
        "title": "Cash backing (OCF ÷ PAT)",
        "definition": "Whether the profit the company reports is backed by real cash coming in. Around 1 or more means the profits are actually being collected.",
        "formula": "Operating cash flow ÷ net profit",
        "guide": "Rough rule: 1.0 or higher is healthy, 0.7–1.0 is acceptable, below 0.5 means profits are mostly on paper. (Not meaningful if net profit is ₹0 or negative.)",
        "direction": "up", "bands": [0.3, 0.7, 1.0, 1.3], "unit": "x", "metric": "ocf_to_net_profit",
    },
    "roe": {
        "title": "ROE — return on equity",
        "definition": "How much profit the company generates for every ₹100 of shareholders' own money. A 20% ROE means ₹20 of yearly profit per ₹100 of net worth.",
        "formula": "Last 12 months' net profit (TTM) ÷ shareholders' equity × 100",
        "guide": "Rough rule: under ~8% is weak, 12–18% is good, above ~20% is excellent. Be careful: very high ROE can also come from heavy borrowing rather than great profits.",
        "direction": "up", "bands": [6, 12, 18, 25], "unit": "%", "metric": "roe_pct",
    },
    "roce": {
        "title": "ROCE — return on capital employed",
        "definition": "How much operating profit the business earns for every ₹100 of money working in it (equity plus borrowed long-term money). A rough measure of how well the company uses all its capital.",
        "formula": "ORBIT's rough proxy: latest-quarter operating profit ÷ capital employed × 100 — not annualised, and not a filing ROCE",
        "guide": "Rough rule: under ~8% is weak, 12–20% is good, above 20% is excellent. A proxy that is not annualised reads lower than the yearly figure.",
        "direction": "up", "bands": [5, 10, 16, 24], "unit": "%", "metric": None,
    },
    "debt_to_equity": {
        "title": "Debt to equity (D/E)",
        "definition": "How much the company has borrowed compared with what shareholders own. A D/E of 0.5 means ₹50 of debt for every ₹100 of shareholders' money.",
        "formula": "Total debt ÷ shareholders' equity",
        "guide": "Rough rule: under 0.5 is conservative, 0.5–1.0 is moderate, above 2 is high (banks and lenders normally carry much more debt — compare within the industry).",
        "direction": "down", "bands": [0.4, 0.8, 1.5, 2.5], "unit": "x", "metric": "debt_to_equity",
    },
    "debt_to_rev": {
        "title": "Debt ÷ revenue",
        "definition": "How many years of sales the company's total debt equals. A value of 0.5 means the debt is about half of one year's revenue.",
        "formula": "Total debt ÷ revenue",
        "guide": "Lower is safer. Rough rule: under 0.3 is comfortable, 0.3–0.8 is manageable, above 1.5 is heavy — but capital-heavy industries always carry more.",
        "direction": "down", "bands": [0.2, 0.5, 1.0, 2.0], "unit": "x", "metric": "debt_to_revenue",
    },

    # ---------------- price & technicals ----------------
    "period": {
        "title": "Statement period",
        "definition": "The date on which the company's reporting period ended (usually a quarter or a full year). All numbers in a row belong to that period.",
        "formula": "From the stored statement record",
        "guide": "Not good or bad — always check which period a number belongs to before comparing.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "open": {
        "title": "Open",
        "definition": "The price of the share at the start of the trading day (the first trade of the session).",
        "formula": "From the last stored trading session",
        "guide": "Not good or bad on its own. Compare with the previous close: opening much higher is called a gap-up, much lower a gap-down.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "close": {
        "title": "Close (closing price)",
        "definition": "The final price at which the share traded when the market closed for that session. ORBIT shows the latest stored close.",
        "formula": "Last traded price of the session",
        "guide": "Not good or bad on its own — the change versus the previous close tells you the day's move.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "prev_close": {
        "title": "Previous close",
        "definition": "The closing price of the session just before the latest one. Today's change is measured against it.",
        "formula": "Close of the previous stored session",
        "guide": "Not good or bad — it is the reference point for today's gain or loss.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "volume": {
        "title": "Volume (traded quantity)",
        "definition": "The number of shares bought and sold during the session. High volume means many market participants are trading it.",
        "formula": "From the last stored trading session",
        "guide": "Not good or bad by itself. A price move on high volume is considered more meaningful than the same move on low volume.",
        "direction": "context", "bands": None, "unit": "shares", "metric": None,
    },
    "today_low": {
        "title": "Today's low",
        "definition": "The lowest price at which the share traded during the latest session.",
        "formula": "From the last stored trading session",
        "guide": "Not good or bad — it is the bottom of today's price range.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "today_high": {
        "title": "Today's high",
        "definition": "The highest price at which the share traded during the latest session.",
        "formula": "From the last stored trading session",
        "guide": "Not good or bad — it is the top of today's price range.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "week52_low": {
        "title": "52-week low",
        "definition": "The lowest price the share touched over the last 52 weeks (about 252 trading sessions). Traders watch it as a reference for where buyers stepped in before.",
        "formula": "Lowest stored low of the last 252 sessions",
        "guide": "Not good or bad on its own. A price close to its 52-week low means the stock has been beaten down — which can be an opportunity or a warning. Near the high means it has been strong.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "week52_high": {
        "title": "52-week high",
        "definition": "The highest price the share touched over the last 52 weeks (about 252 trading sessions).",
        "formula": "Highest stored high of the last 252 sessions",
        "guide": "Not good or bad on its own. A stock near its 52-week high is showing strength; near its low it is showing weakness. Compare with the 52-week low to see the full range.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "rsi": {
        "title": "RSI-14 — relative strength index",
        "definition": "A 0–100 gauge of how stretched the recent price move is. It compares the size of recent up-days with recent down-days over 14 sessions.",
        "formula": "100 − (100 ÷ (1 + average gain ÷ average loss)) over 14 sessions",
        "guide": "Rough rule: above 70 is 'overheated' (stretched up), below 30 is 'washed out' (stretched down), and 40–60 is neutral. It is context only — strong stocks can stay above 70 for a long time and still keep rising.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "ma": {
        "title": "MA — simple moving average",
        "definition": "The plain average of the closing prices over the last N sessions (10, 20 or 50). It smooths out daily noise so you can see the trend.",
        "formula": "Sum of the last N closes ÷ N",
        "guide": "Price above its moving average is generally read as an uptrend, below as a downtrend. It is a trend description, not a buy or sell signal.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "ema": {
        "title": "EMA — exponential moving average",
        "definition": "Like a moving average, but it gives more weight to the most recent days, so it turns faster when the price changes direction.",
        "formula": "EMA today = close × k + yesterday's EMA × (1 − k), where k = 2 ÷ (N + 1)",
        "guide": "Price above its EMA is read as short-term strength, below as weakness. It still describes the trend — it does not predict the next move.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "pivot": {
        "title": "Pivot points (Pivot, R1–R3, S1–S3)",
        "definition": "Textbook support and resistance levels calculated from the last session's high, low and close. 'Support' (S) is where buyers have tended to step in on dips; 'resistance' (R) is where sellers have tended to appear on rallies; the 'pivot' is the centre line.",
        "formula": "Pivot = (High + Low + Close) ÷ 3 · R1 = 2×Pivot − Low · S1 = 2×Pivot − High · R2 = Pivot + (High − Low) · S2 = Pivot − (High − Low) · R3 = High + 2×(Pivot − Low) · S3 = Low − 2×(High − Pivot)",
        "guide": "Not good or bad — they are reference levels. Price above the pivot is read as stronger, below as weaker. Traders use them to plan entries and exits; they are not guarantees.",
        "direction": "context", "bands": None, "unit": "₹", "metric": None,
    },
    "delivery": {
        "title": "Delivery percentage",
        "definition": "How much of the day's traded volume was actually taken into the buyer's demat account for keeps, instead of being bought and sold within the same day.",
        "formula": "Delivery quantity ÷ total traded quantity × 100",
        "guide": "Higher delivery % suggests genuine investor buying rather than short-term trading — but it is only shown when a data source provides it. ORBIT's free sources do not, so it stays blank.",
        "direction": "up", "bands": [20, 35, 50, 65], "unit": "%", "metric": None,
    },
    "volatility": {
        "title": "Volatility (20-day, annualised)",
        "definition": "How jumpy the price has been recently: the typical size of daily moves over 20 sessions, scaled up to a yearly figure.",
        "formula": "Standard deviation of daily returns over 20 sessions × √252 × 100",
        "guide": "Rough rule: under ~18% is calm, 18–30% is normal, above 40% is very jumpy. Higher volatility means bigger swings in both directions — it is a risk measure, not a quality measure.",
        "direction": "down", "bands": [15, 25, 35, 50], "unit": "%", "metric": None,
    },
    "return": {
        "title": "Return over a period",
        "definition": "How much the share price has moved over the chosen period (1, 3, 6 or 12 months), as a percentage.",
        "formula": "Latest close ÷ close at the start of the period − 1",
        "guide": "Positive is a gain, negative is a loss. Short-period returns are noisy; a 1-year number tells you more than a 1-month one.",
        "direction": "up", "bands": [-20, 0, 12, 30], "unit": "%", "metric": None,
    },
    "vs_sma": {
        "title": "Price vs moving average",
        "definition": "How far above or below its moving average the share price is trading right now, as a percentage.",
        "formula": "Last close ÷ moving average − 1, as %",
        "guide": "Positive = price above its average (uptrend), negative = below (downtrend). Extremely stretched values (30%+) often cool off, but strong trends can stay stretched for a long time.",
        "direction": "up", "bands": [-10, 0, 8, 20], "unit": "%", "metric": None,
    },
    "vs_nifty": {
        "title": "Return vs NIFTY 50",
        "definition": "How much better or worse this share did compared with the NIFTY 50 index — India's big-company benchmark — over the same 3 months, in percentage points.",
        "formula": "Stock 3-month return − NIFTY 50 3-month return",
        "guide": "Positive means it beat the market; negative means it lagged it. Compare over longer periods, not just one quarter.",
        "direction": "up", "bands": [-10, 0, 5, 15], "unit": "pp", "metric": None,
    },

    # ---------------- ORBIT scorecard (Block 2) ----------------
    "sc_momentum": {
        "title": "ORBIT Momentum score",
        "definition": "A 0–10 reading of how strong the share's price trend is, built from ORBIT's own price variables (1-month and 3-month returns, price vs 50-day average, trend strength and RSI).",
        "formula": "Average of five line-mapped variables: 3M return (−20%→0, +30%→10), 1M return (−10%→0, +15%→10), trend strength (−10→0, +10→10), RSI (55→10, 100→1) and price vs 50-day average (−15%→0, +15%→10)",
        "guide": "Rough rule: 7+ means strong upward momentum, 4–7 is mixed, below 4 means the price trend is weak. Momentum can reverse quickly — it describes the past trend, not the future.",
        "direction": "up", "bands": [2, 4.5, 6.5, 8.5], "unit": "/10", "metric": None,
    },
    "sc_quality": {
        "title": "ORBIT Quality score",
        "definition": "A 0–10 reading of how healthy the business looks from its statements: operating margin, net margin, whether profit is backed by cash, debt level and the overall health bar.",
        "formula": "Average of line-mapped variables: operating margin (0%→0, 30%→10), net margin (0%→0, 20%→10), OCF÷PAT (0→0, 1.5→10), debt÷revenue (0→10, 2→0) and stock health bar ÷ 10",
        "guide": "Rough rule: 7+ is healthy, 4–7 is average, below 4 means weak profitability, weak cash backing or high debt. Computed only from stored statements.",
        "direction": "up", "bands": [2, 4.5, 6.5, 8.5], "unit": "/10", "metric": None,
    },
    "sc_growth": {
        "title": "ORBIT Growth score",
        "definition": "A 0–10 reading of how fast revenue and profit are growing versus a year earlier, from ORBIT's own growth variables.",
        "formula": "Average of: revenue growth (−10%→0, +30%→10) and profit growth (−20%→0, +40%→10)",
        "guide": "Rough rule: 7+ is fast growth, 4–7 is moderate, below 4 means flat or shrinking. One quarter can be distorted, so check the trend over several periods.",
        "direction": "up", "bands": [2, 4.5, 6.5, 8.5], "unit": "/10", "metric": None,
    },
    "sc_value": {
        "title": "ORBIT Value score",
        "definition": "A 0–10 reading of whether the share looks cheap or expensive for the profit and net worth it delivers. Higher means cheaper.",
        "formula": "Average of: P/E (60→0, 10→10, where profit is positive) and P/B (12→0, 2→10)",
        "guide": "Rough rule: 7+ means cheap on these two measures, 4–7 is fair, below 4 is expensive. These are fixed reference bands — not compared with the industry — so a fast-growing company can score low and still be fairly priced.",
        "direction": "up", "bands": [2, 4.5, 6.5, 8.5], "unit": "/10", "metric": None,
    },

    # ---------------- ORBIT health-bar style names ----------------
    "stock_health": {
        "title": "Stock health bar",
        "definition": "A 0–100 summary of how solid the business looks: averaging four checks — operating margin, net margin, debt load and cash backing.",
        "formula": "Average of four 0–100 component scores (see the Health Bars panel for each one's formula, industry average and own-history median)",
        "guide": "Higher is better: roughly 70+ is strong, 45–70 is average, below 45 is weak. It measures business quality, not whether the share price is cheap.",
        "direction": "up", "bands": [25, 45, 65, 80], "unit": "/100", "metric": None,
    },
    "bankruptcy_risk": {
        "title": "Distress-risk bar",
        "definition": "A 0–100 scorecard built from leverage, profitability and cash-conversion risks. Higher means riskier — the opposite direction of the other bars.",
        "formula": "Average of leverage risk, profitability risk and cash-conversion risk scores (0–100 each)",
        "guide": "Lower is better: under ~25 is low risk, 25–50 is moderate, above 50 is a warning. It is a transparent scorecard, NOT Altman's Z-score and not a prediction of default.",
        "direction": "down", "bands": [20, 35, 50, 70], "unit": "/100", "metric": None,
    },
    "cash_flow_bar": {
        "title": "Cash-flow bar",
        "definition": "A 0–100 check of whether profit keeps turning into real cash, consistently across periods.",
        "formula": "Average of latest cash backing (OCF ÷ net profit) and the share of periods with positive cash conversion",
        "guide": "Higher is better: roughly 70+ means strong cash conversion, below 45 means profits often fail to show up as cash — worth a closer look.",
        "direction": "up", "bands": [25, 45, 65, 80], "unit": "/100", "metric": None,
    },
    # ---------------- quant lab (Block 6) ----------------
    "sharpe": {
        "title": "Sharpe ratio",
        "definition": "How much return a stock (or strategy) delivered for each unit of bumpiness it put you through. A higher Sharpe means smoother gains; a negative Sharpe means the average return was negative.",
        "formula": "average daily return ÷ standard deviation of daily returns × √252  (0% risk-free rate assumed in ORBIT)",
        "guide": "Very rough reading: below 0 means the average return was negative over the stored period; 0–0.5 is weak, 0.5–1 is decent, above 1 is strong for a single stock. It is computed from the stored closes only and can change completely if a different period is stored.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "sortino": {
        "title": "Sortino ratio",
        "definition": "Like the Sharpe ratio, but only down-days count as risk. Up-side swings don't get punished, so a stock that jumps up often isn't marked down for it.",
        "formula": "average daily return ÷ downside deviation of daily returns × √252  (0% target return)",
        "guide": "Same rough reading as Sharpe: negative is negative, above ~1 is strong. Sortino is usually higher than Sharpe for stocks that rally sharply.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "max_drawdown": {
        "title": "Max drawdown",
        "definition": "The deepest fall from a peak to the following low, using stored closing prices. It answers: if you had bought at the worst peak, how far down were you at the worst moment?",
        "formula": "(trough close ÷ earlier peak close) − 1, taking the worst pair in order",
        "guide": "Shown as a negative %. Smaller (closer to 0) is gentler. A −40% drawdown means the price fell 40% from a high before recovering. The dates show when it happened.",
        "direction": "context", "bands": None, "unit": "%", "metric": None,
    },
    "var95": {
        "title": "Historical VaR-95 (1-day)",
        "definition": "Value at Risk at 95%: the daily loss that was only exceeded in the worst 5% of stored sessions (about 1 day in 20). It is the 5th percentile of past daily returns.",
        "formula": "5th percentile of the sorted daily returns (simple historical method)",
        "guide": "Example: −2.3% means on 1 in 20 stored days the stock fell more than 2.3%. It is not a worst case — rare crashes can be far bigger than the 5th percentile.",
        "direction": "context", "bands": None, "unit": "%", "metric": None,
    },
    "beta": {
        "title": "Beta (vs NIFTY)",
        "definition": "How much this stock tended to move when NIFTY moved 1%. Beta 1.2 means it moved about 1.2% for each 1% in the index; 0.8 means it was calmer than the market.",
        "formula": "covariance(stock daily return, index daily return) ÷ variance(index daily return), on dates both are stored",
        "guide": "Above 1 = more swingy than the market, below 1 = less swingy, negative = moved opposite to the market. ORBIT only computes it when NIFTY prices are stored in Neon; otherwise it stays “—”.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "backtest": {
        "title": "Backtest",
        "definition": "Replaying a fixed rule on past stored prices to see what would have happened, with costs, and comparing it with simply buying and holding. It is research on the past, not a promise.",
        "formula": "equity_t = equity_(t−1) × (1 + position_t × return_t − cost × |position_t − position_(t−1)|); signal at day t uses only data up to day t−1",
        "guide": "Always look at it next to buy & hold over the same period. A rule that beat holding in one stock's past often does not repeat; one stock is a tiny sample.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "sma_cross": {
        "title": "SMA crossover rule (20 vs 50)",
        "definition": "A classic trend rule: stay invested while the 20-session average price is above the 50-session average, and sit in cash when it drops below. The averages are computed only from prices known before the trade.",
        "formula": "hold if SMA(fast) > SMA(slow) at the previous close, else cash; the change is filled on the next session",
        "guide": "It tends to capture long trends but gets whipsawed in sideways markets, paying costs each time it switches. ORBIT shows the number of trades and the cost you set so the churn is visible.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "kalman": {
        "title": "Kalman filter (fair line + drift)",
        "definition": "A running estimate of where the price 'should' be (the fair line) and which way it is drifting, updated a little each day. It trusts a single noisy close less and a persistent move more.",
        "formula": "predict level = level + slope; gap = close − level; K = uncertainty ÷ (uncertainty + observation noise); level += K × gap; slope += K' × gap",
        "guide": "z-score shows how surprising today's close is: about 0 is normal, beyond ±2 is unusual for this stock's own noise. Price above the line with rising drift = the filter sees an up-trend; it lags turning points and never predicts.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
    "position_size": {
        "title": "Position size",
        "definition": "How many shares to buy so that, if the stop-loss price is hit, the loss equals a fixed small % of your portfolio (for example 1–2%).",
        "formula": "quantity = floor((portfolio × risk% ÷ 100) ÷ |entry price − stop price|)",
        "guide": "Smaller stops allow bigger positions for the same risk. It is arithmetic only — a gap-down can jump past your stop and lose more than planned.",
        "direction": "context", "bands": None, "unit": "", "metric": None,
    },
}

# Labels as they appear on the screen -> glossary key.
ALIASES = {
    "cagr": "cagr", "3y cagr": "cagr", "compound annual growth rate": "cagr",
    "revenue cagr": "rev_cagr", "profit (pat) cagr": "pat_cagr", "pat cagr": "pat_cagr",
    "1y (ttm)": "growth_1y", "growth": "growth_1y", "ttm": "ttm", "yoy": "yoy",
    "revenue yoy": "revenue_yoy",
    "mkt cap": "mcap", "market cap": "mcap", "market capitalisation": "mcap",
    "p/e": "pe", "pe": "pe", "p/e (ttm)": "pe", "price to earnings": "pe",
    "p/b": "pb", "pb": "pb", "p/b ratio": "pb",
    "industry p/e": "industry_pe", "eps": "eps", "eps (ttm)": "eps",
    "book value": "book_value", "face value": "face_value",
    "div yield": "div_yield", "dividend yield": "div_yield",
    "shares": "shares", "shares outstanding": "shares",
    "revenue": "revenue", "sales": "revenue", "revenue (latest)": "revenue",
    "operating profit": "operating_profit", "op. profit": "operating_profit",
    "net profit": "net_profit", "pat": "net_profit",
    "operating margin": "opm", "opm": "opm", "opm %": "opm",
    "net margin": "npm", "npm": "npm",
    "total debt": "total_debt", "debt": "total_debt",
    "equity": "equity", "shareholders' equity": "equity", "shareholders’ equity": "equity",
    "total assets": "total_assets", "capital employed": "capital_employed",
    "operating cash flow": "ocf", "op. cash flow": "ocf", "ocf": "ocf",
    "cash backing": "ocf_pat", "cash backing (ocf÷pat)": "ocf_pat", "ocf÷pat": "ocf_pat",
    "roe": "roe", "roce": "roce",
    "debt to equity": "debt_to_equity", "debt-to-equity": "debt_to_equity", "d/e": "debt_to_equity",
    "debt ÷ revenue": "debt_to_rev", "debt/revenue": "debt_to_rev",
    "latest period": "period", "period": "period", "period ended": "period",
    "open": "open", "prev. close": "prev_close", "previous close": "prev_close", "close": "close", "c": "close",
    "volume": "volume",
    "today's low": "today_low", "today's high": "today_high",
    "52 week low": "week52_low", "52w low": "week52_low", "52-week low": "week52_low",
    "52 week high": "week52_high", "52w high": "week52_high", "52-week high": "week52_high",
    "rsi": "rsi", "rsi-14": "rsi", "rsi 14": "rsi", "rsi_14": "rsi",
    "ma": "ma", "sma": "ma", "moving average": "ma", "ema": "ema",
    "pivot": "pivot", "r1": "pivot", "r2": "pivot", "r3": "pivot",
    "s1": "pivot", "s2": "pivot", "s3": "pivot", "pivot points": "pivot",
    "delivery": "delivery", "delivery %": "delivery", "delivery percentage": "delivery",
    "volatility": "volatility", "volatility 20d (ann.)": "volatility",
    "1m return": "return", "3m return": "return", "6m return": "return", "1y return": "return",
    "vs sma-50": "vs_sma", "vs sma-200": "vs_sma",
    "vs nifty 3m (pp)": "vs_nifty",
    "momentum": "sc_momentum", "quality": "sc_quality", "value": "sc_value", "sc_growth": "sc_growth",
    "stock health": "stock_health", "bankruptcy risk": "bankruptcy_risk", "cash flow": "cash_flow_bar",
    # quant lab
    "sharpe ratio": "sharpe", "sortino ratio": "sortino", "sortino": "sortino",
    "max drawdown": "max_drawdown", "drawdown": "max_drawdown", "mdd": "max_drawdown",
    "var": "var95", "var-95": "var95", "var95": "var95", "value at risk": "var95", "historical var": "var95",
    "beta": "beta", "backtest": "backtest", "backtesting": "backtest",
    "sma crossover": "sma_cross", "sma cross": "sma_cross", "crossover": "sma_cross", "golden cross": "sma_cross",
    "kalman": "kalman", "kalman filter": "kalman", "fair line": "kalman",
    "position size": "position_size", "position sizing": "position_size", "position-size": "position_size",
    "quant lab": "backtest",
}

# ORBIT variable names (Block 2) that map onto a glossary term for industry averages.
VARIABLE_TO_TERM = {
    "fin_operating_margin_pct": "opm",
    "fin_net_margin_pct": "npm",
    "fin_debt_to_revenue": "debt_to_rev",
    "fin_ocf_to_net_profit": "ocf_pat",
    "fin_revenue_growth_pct": "revenue_yoy",
    "fin_net_profit_growth_pct": "pat_cagr",
    "health_stock_health_bar": "stock_health",
    "health_bankruptcy_risk_bar": "bankruptcy_risk",
    "health_cash_flow_bar": "cash_flow_bar",
    "return_1m_pct": "return",
    "return_3m_pct": "return",
    "rsi_14": "rsi",
    "volatility_20d_annual_pct": "volatility",
    "price_vs_sma_50_pct": "vs_sma",
    "price_vs_sma_20_pct": "vs_sma",
    "price_vs_sma_200_pct": "vs_sma",
}


def resolve(key):
    k = (key or "").strip().lower()
    if k in TERMS:
        return k
    return ALIASES.get(k)


def _health(value, direction, bands):
    """Transparent 0-100 reading from value and bands (see module docstring)."""
    if value is None or not bands or direction == "context":
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if direction == "up":
        pts = [0.0, 33.0, 66.0, 100.0]
        if v <= bands[0]:
            s = 0.0
        elif v >= bands[3]:
            s = 100.0
        else:
            s = 0.0
            for i in range(3):
                if bands[i] <= v <= bands[i + 1]:
                    span = (bands[i + 1] - bands[i]) or 1
                    s = pts[i] + (v - bands[i]) / span * (pts[i + 1] - pts[i])
                    break
    else:  # down: bands = [excellent, good, ok, poor]
        if v <= bands[0]:
            s = 100.0
        elif v >= bands[3]:
            s = 0.0
        else:
            s = 0.0
            for i in range(3):
                if bands[i] <= v <= bands[i + 1]:
                    span = (bands[i + 1] - bands[i]) or 1
                    s = 100.0 - (v - bands[i]) / span * (100.0 - [66.0, 33.0, 0.0][i])
                    break
    return round(max(0.0, min(100.0, s)), 1)


def _verdict(score, direction):
    if score is None:
        return None
    if direction == "down":
        # lower value = higher score = good
        if score >= 77:
            return "Low / good"
        if score >= 55:
            return "Fairly good"
        if score >= 33:
            return "Average"
        return "High — caution"
    if score >= 77:
        return "Strong"
    if score >= 55:
        return "Healthy"
    if score >= 33:
        return "Average"
    return "Weak — caution"


def _fmt(v, unit):
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    av = abs(v)
    txt = ("%.2f" % v) if av < 10 else ("%.1f" % v) if av < 100 else ("%.0f" % v)
    if unit == "%":
        return txt + "%"
    if unit == "x":
        return txt + "×"
    if unit == "₹":
        return "₹" + txt
    if unit == "₹ Cr":
        return "₹" + txt + " Cr"
    if unit == "pp":
        return txt + " pp"
    if unit == "/10":
        return txt + "/10"
    if unit == "/100":
        return txt + "/100"
    if unit == "mn":
        return txt + " mn"
    return txt


def _industry(key, term, symbol):
    """Median of the same-sector peers with stored data. Never guessed."""
    base = {"available": False, "value": None, "display": None, "note": ""}
    metric = term.get("metric")
    if not symbol:
        base["note"] = "Open a stock and tap the figure to see its industry median."
        return base
    if not metric:
        base["note"] = "No industry median is stored for this measure yet — ORBIT only shows one when at least two same-sector companies have the needed stored data, and it does not guess."
        return base
    try:
        from .api import _peer_ratios
        pr = _peer_ratios(symbol)
    except Exception:
        base["note"] = "Industry median could not be loaded right now."
        return base
    med = (pr.get("industry_median") or {}).get(metric)
    n = pr.get("peers_with_data") or 0
    sector = pr.get("sector") or "same"
    if med is None:
        base["note"] = ("Industry median not available yet: needs at least two %s-sector peers with stored statements (currently %d with data). "
                        "Store more companies from the same sector and it will fill in — ORBIT won't guess it." % (sector, n))
        return base
    unit = term.get("metric_unit", term.get("unit") or "")
    label = {"pe": "P/E", "pb": "P/B", "roe_pct": "ROE", "debt_to_equity": "Debt to equity",
             "operating_margin_pct": "operating margin", "net_margin_pct": "net margin",
             "debt_to_revenue": "debt ÷ revenue", "ocf_to_net_profit": "OCF ÷ PAT",
             "revenue": "revenue", "net_profit": "net profit", "eps": "EPS",
             "operating_profit": "operating profit"}.get(metric, metric)
    return {"available": True, "value": med, "display": _fmt(med, unit), "metric": metric,
            "peer_count": n, "sector": sector,
            "note": "Median %s of %d same-sector (%s) stocks with stored statements." % (label, n, sector)}


def term_info(key, symbol=None, value=None, label=None):
    """Full popup payload for one tappable term. `value` is the number shown on screen."""
    raw = (key or "").strip()
    # Block-2 variable names (e.g. fin_operating_margin_pct, agent_trend_strength)
    try:
        from .features import VARIABLE_GUIDE
    except Exception:
        VARIABLE_GUIDE = {}
    if raw in VARIABLE_GUIDE and raw not in TERMS:
        meaning, formula, cat = VARIABLE_GUIDE[raw]
        mapped = VARIABLE_TO_TERM.get(raw)
        t = TERMS.get(mapped) if mapped else None
        out = {
            "key": raw, "title": (t["title"] if t else raw.replace("_", " ")),
            "kind": "variable",
            "definition": meaning,
            "formula": (t["formula"] if t else formula) or formula,
            "variable_formula": formula,
            "guide": (t["guide"] if t else "This is an ORBIT variable, not a good/bad health measure. Its importance is its measured weight in Block 2 — how reliably it predicted returns in the past, checked on data the weight was not fitted on."),
            "direction": (t["direction"] if t else "context"),
            "unit": (t["unit"] if t else ""),
            "bands": (t["bands"] if t else None),
            "current_value": (float(value) if value not in (None, "") else None),
            "industry": _industry(raw, t, symbol) if t else {"available": False, "value": None, "display": None,
                        "note": "No industry median exists for this ORBIT-built variable — it is created from this stock's own data. Its weight on history is shown in Block 2."},
        }
        out["score"] = _health(out["current_value"], out["direction"], out["bands"]) if t else None
        out["verdict"] = _verdict(out["score"], out["direction"]) if out["score"] is not None else None
        return out

    k = resolve(raw) or (resolve(label) if label else None)
    if not k:
        return {"key": raw, "title": (label or raw or "Term"), "kind": "unknown",
                "definition": "ORBIT has no glossary entry for this term yet.",
                "formula": "", "guide": "", "direction": "context", "unit": "", "bands": None,
                "current_value": None, "score": None, "verdict": None,
                "industry": {"available": False, "value": None, "display": None,
                             "note": "No industry median is stored for this term."}}
    t = TERMS[k]
    cur = None
    if value not in (None, ""):
        try:
            cur = float(value)
        except (TypeError, ValueError):
            cur = None
    score = _health(cur, t["direction"], t["bands"])
    return {
        "key": k, "title": t["title"], "kind": "term",
        "definition": t["definition"], "formula": t["formula"], "guide": t["guide"],
        "direction": t["direction"], "unit": t.get("unit", ""), "bands": t["bands"],
        "current_value": cur, "current_display": _fmt(cur, t.get("unit", "")),
        "score": score, "verdict": _verdict(score, t["direction"]) if score is not None else None,
        "industry": _industry(k, t, symbol),
    }


# ---------------------------------------------------------------------------
# Mini explain-AI chat: deterministic answers from the glossary + the stock's
# stored numbers only. It never invents figures and never gives buy/sell advice.
# ---------------------------------------------------------------------------
import re as _re

POPULAR_QUESTIONS = [
    ("What is CAGR?", "What is CAGR?"),
    ("What is P/E?", "What is P/E?"),
    ("What is ROE?", "What is ROE?"),
    ("What is a pivot point?", "What is a pivot point?"),
]


def _find_terms(text):
    ql = " " + _re.sub(r"[^a-z0-9/%.÷]+", " ", (text or "").lower()) + " "
    hits = []
    for alias, key in ALIASES.items():
        a = alias.lower().strip()
        if len(a) < 2:
            continue
        if (" " + a + " ") in ql:
            hits.append((len(a) + 1, key))
        elif len(a) >= 4 and a in ql:
            hits.append((len(a), key))
    hits.sort(reverse=True)
    seen, out = set(), []
    for _, k in hits:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out


def _has(ql, *words):
    return any(w in ql for w in words)


def _term_summary(info, ql):
    """Answer a follow-up about a known term, using only its stored/static info."""
    name = info.get("title") or "This"
    ind = info.get("industry") or {}
    cur = info.get("current_display")
    score = info.get("score")
    verdict = info.get("verdict")
    parts = []
    if _has(ql, "industry", "peer", "sector", "median", "average"):
        if ind.get("available"):
            parts.append("The industry median for %s is %s. %s" % (name, ind.get("display"), ind.get("note") or ""))
            if cur:
                parts.append("This stock shows %s." % cur)
            parts.append("How to read it: " + info.get("guide", ""))
        else:
            parts.append((ind.get("note") or "No industry median is stored for this measure yet."))
    elif _has(ql, "how is", "how are", "calculat", "formula", "derive", "computed", "worked out"):
        parts.append("How %s is worked out: %s" % (name, info.get("formula") or "not stored"))
        if info.get("variable_formula") and info.get("variable_formula") != info.get("formula"):
            parts.append("ORBIT's variable formula: " + info["variable_formula"])
    elif _has(ql, "good", "bad", "healthy", "health", "ok", "okay", "risky", "safe", "worth", "strong", "weak") or (score is not None and _has(ql, "is it")):
        if score is not None:
            parts.append("For this stock, %s reads %s — %s on the 0–100 reading bar (100 = best)." % (name, cur or "—", verdict or "—"))
            parts.append("Rule of thumb: " + info.get("guide", ""))
            if ind.get("available"):
                parts.append("For context, the industry median is %s." % ind.get("display"))
            elif ind.get("note"):
                parts.append(ind.get("note"))
        else:
            parts.append("There is no single good/bad rule for %s. %s" % (name, info.get("guide") or info.get("definition") or ""))
    elif _has(ql, "what", "mean", "explain", "define", "definition", "why"):
        parts.append(info.get("definition") or "")
        if info.get("guide"):
            parts.append("Good or bad? " + info["guide"])
    else:
        # open question: give a compact complete answer
        parts.append(info.get("definition") or "")
        if cur:
            parts.append("This stock's value on screen: %s%s" % (cur, (" — %s (%s/100)" % (verdict, _fmt(score, ""))) if score is not None else ""))
        if ind.get("available"):
            parts.append("Industry median: %s (%s)." % (ind.get("display"), ind.get("note") or ""))
        elif ind.get("note"):
            parts.append(ind["note"])
        if info.get("guide"):
            parts.append("Rule of thumb: " + info["guide"])
    return " ".join(p for p in parts if p).strip()


# ---------------------------------------------------------------------------
# Navigation: ORBI (the built-in page AI) can take you to a block, a section,
# a stock's 2nd-sub page, another stock, or home — from a plain request.
# Each row: (keywords, kind, target, label). Order matters: first match wins,
# so put the more specific phrases first.
# ---------------------------------------------------------------------------
NAV_TARGETS = [
    # v3 · across-stocks pages (open from anywhere)
    (["compare stocks", "compare page", "comparison page", "stock comparison", "compare stocks page", "compare"], "page", "compare", "Compare stocks"),
    (["filter stocks", "filter my stocks", "stock filter", "filter page", "filter"], "page", "filter", "Filter your stocks"),
    (["events radar", "event radar", "corporate events", "events calendar", "dividend calendar", "events page"], "page", "events", "Events radar"),
    (["abnormality", "abnormalities", "unusual activity", "unusual readings", "anomaly", "anomalies", "red flags", "the bubble", "bubble"], "goto", "abnBody", "Abnormality check (the bubble)"),
    (["suggested stocks", "stock suggestions", "suggest stocks", "suggestions", "suggested"], "page", "filter", "Find stocks (filter & suggestions)"),
    (["key stats", "key stats at a glance", "snapshot tiles"], "goto", "keyStats", "Key stats at a glance"),
    (["ai insights", "insights"], "goto", "aiInsights", "AI Insights"),
    (["performance", "52 week", "day range"], "goto", "perfBody", "Performance"),
    (["fundamentals grid", "valuation ratios", "ratios", "fundamentals grid"], "goto", "fundGrid", "Fundamentals grid"),
    (["financial performance", "quarterly results", "quarterly numbers", "yearly numbers", "profit and loss", "p&l", "pnl"], "goto", "finPerfBody", "Financial performance"),
    (["growth"], "goto", "growthBody", "Growth (1Y TTM, 3Y CAGR)"),
    (["data check", "data check by the agent", "missing data", "what is missing"], "goto", "gapBody", "Data check by the agent"),
    (["screener export", "screener data", "screener"], "goto", "screenerBody", "From your Screener export"),
    (["shareholding", "promoter holding", "fii", "dii holding", "ownership"], "goto", "holdingBody", "Shareholding pattern"),
    (["similar stocks", "peers", "peer comparison", "same sector"], "goto", "similarBody", "Similar stocks & peers"),
    (["watchlist", "watch list", "market depth", "bid ask", "bid/ask"], "goto", "watchBody", "Watchlist & market depth"),
    (["all fundamentals", "full statements", "statements", "balance sheet"], "goto", "fundDetails", "All fundamentals — ratios, statements & peers"),
    (["scorecard", "orbit score", "score ring", "orbit rating"], "goto", "scoreBody", "ORBIT scorecard"),
    (["variables", "weights", "orbit variables", "ai variables", "verdict", "orbit ai", "orbit's ai"], "goto", "varsBody", "ORBIT's own AI variables"),
    (["chart", "charts", "price chart", "graph", "price history"], "goto", "chartBody", "Price chart"),
    (["support and resistance", "support", "resistance", "pivot", "pivots"], "goto", "pivBody", "Support and Resistance"),
    (["moving averages", "moving average", "ema", "sma"], "goto", "maBody", "Moving averages"),
    (["delivery", "delivery %", "delivery percentage"], "goto", "dlvBody", "Delivery volume percentage"),
    (["heatmap", "heat map", "sector heatmap"], "goto", "heatBody", "Sector heatmap"),
    (["operations map", "operation map", "where is the company", "location", "hq"], "goto", "opsBody", "Operations map"),
    (["events", "dividends", "corporate actions", "splits"], "goto", "eventsWrap", "Events"),
    (["ask about a topic", "topic connection", "news about", "newsletters", "news", "headlines"], "goto", "topicQ", "News & newsletter AI"),
    (["kalman filter", "kalman", "fair line"], "goto", "kalmanCard", "Kalman filter (Quant lab, Block 6)"),
    (["quant lab", "quant finance", "quant", "risk stats", "risk statistics", "strategy backtest", "backtest", "position size", "position sizing"], "goto", "quantBody", "Quant lab (Block 6)"),
    (["momentum model", "orbit momentum model", "the model", "probability bubble", "model bubble"], "goto", "abnBody", "Abnormality check & momentum model"),
    (["kronos", "ai models", "other models", "models"], "goto", "kronosResult", "AI models (Kronos)"),
    (["import csv", "import", "upload", "screener file", "csv"], "goto", "impFile", "Import a CSV (Block 6)"),
    (["notes", "note", "my notes"], "goto", "noteText", "Your notes"),
    (["alerts", "price alert", "alert"], "goto", "alertTarget", "Price alerts"),
    (["practice portfolio", "portfolio", "holdings"], "goto", "pfBody", "Practice portfolio"),
    (["trust", "data source", "licence", "license"], "goto", "trustBody", "Trust checks"),
    (["clear data", "clear neon", "delete data", "storage"], "goto", "clearStockBtn", "Clear stored data in Neon"),
    (["home", "main page", "front page", "start", "search", "back"], "home", None, "Home page"),
    # 2nd-sub pages
    (["fundamentals page", "full fundamentals page", "fundamentals"], "sub", "fund", "Fundamentals"),
    (["charts page", "technicals", "technical page"], "sub", "charts", "Charts & technicals"),
    (["news page", "newsletter ai"], "sub", "news", "News & newsletter AI"),
    (["variables page", "orbit ai page"], "sub", "vars", "ORBIT AI variables"),
    (["ai models page", "models page"], "sub", "models", "Other AI models"),
    (["data room", "data room page", "data room full page", "room"], "sub", "room", "Your data room"),
]

_NAV_VERBS = ("open ", "go to ", "goto ", "take me to ", "take me ", "show me ", "show ", "navigate to ",
              "navigate ", "jump to ", "jump ", "scroll to ", "scroll ", "where is ", "where's ", "bring up ",
              "pull up ", "view ", "find ", "help me with ", "i want to see ", "i want ", "let's go to ", "lets go to ")


def _nav_request(q):
    ql = (q or "").lower().strip().rstrip("?!. ")
    if not ql:
        return None
    body = ql
    had_verb = False
    for v in _NAV_VERBS:
        if ql.startswith(v):
            body = ql[len(v):].strip()
            had_verb = True
            break
    if body.startswith("the "):
        body = body[4:]
    for words, kind, target, label in NAV_TARGETS:
        for w in words:
            if body == w or body.startswith(w) or (" " + w + " ") in (" " + body + " ") or body.endswith(" " + w):
                return {"kind": kind, "target": target, "block": target if kind == "sub" else None,
                        "label": label}
    # "open <something>" that is not a section → probably a stock ticker
    if had_verb:
        rest = body
        for tail in (" page", " section", " block", " tab", " stock", " share", " shares"):
            if rest.endswith(tail):
                rest = rest[: -len(tail)].strip()
        rest = rest.replace("stock ", "").replace("shares of ", "").replace("share of ", "").strip()
        if 1 <= len(rest) <= 20 and " " not in rest and _re.match(r"^[a-z0-9&.-]+$", rest):
            sym = rest.upper()
            if not any(k == "home" for k in ()) and sym not in ("HOME", "BACK", "TOP"):
                return {"kind": "stock", "symbol": sym, "label": sym}
    return None


# Everyday company names → NSE ticker (stable naming facts, used only to match
# what the user typed in the compare chat; the NSE directory covers everything else).
_NAME_ALIASES = {
    "tcs": "TCS", "tata consultancy": "TCS", "tata consultancy services": "TCS",
    "infosys": "INFY", "infy": "INFY", "wipro": "WIPRO", "hcl": "HCLTECH", "hcl tech": "HCLTECH",
    "hcltech": "HCLTECH", "hcl technologies": "HCLTECH", "tech mahindra": "TECHM", "ltimindtree": "LTIM",
    "reliance": "RELIANCE", "ril": "RELIANCE", "reliance industries": "RELIANCE",
    "hdfc bank": "HDFCBANK", "icici bank": "ICICIBANK", "icici": "ICICIBANK", "hdfc": "HDFCBANK",
    "sbi": "SBIN", "state bank": "SBIN", "state bank of india": "SBIN", "axis bank": "AXISBANK",
    "kotak": "KOTAKBANK", "kotak bank": "KOTAKBANK", "kotak mahindra bank": "KOTAKBANK",
    "itc": "ITC", "larsen": "LT", "l&t": "LT", "larsen and toubro": "LT", "larsen & toubro": "LT",
    "airtel": "BHARTIARTL", "bharti airtel": "BHARTIARTL", "bajaj finance": "BAJFINANCE",
    "maruti": "MARUTI", "maruti suzuki": "MARUTI", "tata motors": "TATAMOTORS", "tata steel": "TATASTEEL",
    "sun pharma": "SUNPHARMA", "asian paints": "ASIANPAINT", "nestle": "NESTLEIND", "nestle india": "NESTLEIND",
    "hul": "HINDUNILVR", "hindustan unilever": "HINDUNILVR", "ntpc": "NTPC", "ongc": "ONGC",
    "power grid": "POWERGRID", "coal india": "COALINDIA", "adani enterprises": "ADANIENT",
    "adani ports": "ADANIPORTS", "titan": "TITAN", "titan company": "TITAN", "ultratech": "ULTRACEMCO",
    "ultratech cement": "ULTRACEMCO", "dr reddy": "DRREDDY", "dr reddys": "DRREDDY", "cipla": "CIPLA",
    "divis": "DIVISLAB", "divis lab": "DIVISLAB", "bajaj auto": "BAJAJ-AUTO", "hero motocorp": "HEROMOTOCO",
    "m&m": "M&M", "mahindra": "M&M", "tata consumer": "TATACONSUM", "vedanta": "VEDL", "jsw steel": "JSWSTEEL",
    "hindalco": "HINDALCO", "grasim": "GRASIM", "indusind": "INDUSINDBK", "bank of baroda": "BANKBARODA",
    "pnb": "PNB", "punjab national bank": "PNB", "canara bank": "CANBK", "yes bank": "YESBANK",
}

_CMP_WORD = _re.compile(r"\b(compare|comparison|versus|vs\.?|v/s)\b", _re.I)
_CMP_SPLIT = _re.compile(r"\s*(?:,|&|\band\b|\bwith\b|\bvs\.?\b|\bversus\b|\bv/s\b|\bagainst\b|\bto\b)\s*", _re.I)


def _resolve_stock(part, raw_part=None):
    """Turn a typed name or ticker ("tcs", "infosys", "HDFC Bank") into an NSE symbol.
    Uses stored symbols + the NSE directory already held in memory (loaded by the
    home-page autofill); falls back to the typed word as a ticker only when the
    user typed it in capitals (e.g. INFY). Returns None if it cannot be matched."""
    w = (part or "").strip().lower()
    if not w or len(w) > 40:
        return None
    clean = _re.sub(r"[^A-Z0-9&.\-]", "", w.upper())
    if not clean:
        return None
    alias_key = _re.sub(r"\s+", " ", _re.sub(r"[^a-z0-9& ]+", " ", w)).strip()
    alias_key = _re.sub(r"\s+(ltd|limited|shares?|stock)$", "", alias_key).strip()
    if alias_key in _NAME_ALIASES:
        return _NAME_ALIASES[alias_key]
    try:
        from . import db as _db
        known = set(_db.distinct_symbols()) | {x["symbol"].upper() for x in _db.list_watchlist()}
    except Exception:
        _db, known = None, set()
    directory = []
    try:
        from .sources import peek_stock_directory
        directory = peek_stock_directory("nse") or []
    except Exception:
        directory = []
    names = {str(d.get("symbol") or "").upper(): (d.get("name") or "") for d in directory if d.get("symbol")}
    all_syms = set(names) | known
    if clean in all_syms and len(clean) >= 2:
        return clean
    words = [x for x in _re.split(r"[^a-z0-9]+", w) if len(x) >= 2]
    if not words:
        return None
    cands = []
    for sym, nm in names.items():
        ln = (nm or "").lower()
        if ln and all(x in ln for x in words):
            cands.append((len(ln), sym))
    if not cands and _db is not None:
        try:
            for item in _db.get_records("instruments", limit=50000):
                p = item.get("payload") or {}
                sym = str(p.get("symbol") or item.get("symbol") or "").upper()
                ln = str(p.get("company_name") or "").lower()
                if sym and ln and all(x in ln for x in words):
                    cands.append((len(ln), sym))
        except Exception:
            pass
    if cands:
        cands.sort()
        return cands[0][1]
    original = (raw_part if raw_part is not None else part) or ""
    if original.strip().isupper() and 2 <= len(clean) <= 12 and " " not in original.strip():
        return clean
    return None


def _compare_request(q):
    """Return a list of resolved symbols if the message is a compare request
    ("compare TCS vs Infosys", "TCS vs INFY", "compare HCL and Wipro"), else None.
    An empty list means compare intent was detected but fewer than two stocks matched."""
    text = (q or "").strip()
    if not text or not _CMP_WORD.search(text):
        return None
    body = _re.sub(r"^\s*(please\s+|can you\s+|could you\s+)?(compare|comparison of|comparison between|comparison|versus|vs\.?)?\s*", "", text, flags=_re.I)
    parts = _CMP_SPLIT.split(body)
    syms = []
    for part in parts:
        part = _re.sub(r"^\s*(compare|comparison of|between|stocks? of|stock|shares? of|share of)\s+", "", part.strip(), flags=_re.I)
        part = _re.sub(r"\s+(stocks?|shares?|please)\s*$", "", part, flags=_re.I).strip(" ?!.")
        if not part or len(part) > 40:
            continue
        s = _resolve_stock(part, part)
        if s and s not in syms:
            syms.append(s)
    return syms[:4]


def answer_question(question, symbol=None, key=None, value=None, label=None):
    """Mini chat reply. Returns {"answer", "term", "suggestions"}.
    Everything comes from the glossary + stored data — nothing is invented."""
    q = (question or "").strip()
    ql = q.lower()
    suggestions = []

    # 0) compare request: "compare TCS vs Infosys" → open the Compare page with both filled in
    cmp_syms = _compare_request(q)
    if cmp_syms and len(cmp_syms) >= 2:
        label_c = " vs ".join(cmp_syms)
        return {"answer": "Opening the side-by-side comparison of %s. It highlights which side is higher or lower in each row — it doesn't say which one to buy." % label_c,
                "term": None,
                "nav": {"kind": "page", "target": "compare", "query": ",".join(cmp_syms), "label": "Compare " + label_c},
                "suggestions": [{"label": "Compare TCS vs INFY", "q": "compare TCS vs INFY"},
                                {"label": "Filter my stocks", "q": "open filter stocks"},
                                {"label": "Events radar", "q": "open events radar"}]}

    # 1) navigation first: "open charts", "show shareholding", "open TCS", "go home"
    nav = _nav_request(q)
    if nav is not None:
        if nav["kind"] == "home":
            msg = "Sure — taking you to the home page."
        elif nav["kind"] == "stock":
            msg = "Opening %s on its stock page." % nav["symbol"]
        elif nav["kind"] == "sub":
            msg = "Opening the full %s page%s." % (nav["label"], (" for " + symbol) if symbol else " (open a stock first)")
        else:
            msg = "Taking you to %s." % nav["label"]
        return {"answer": msg, "term": None, "nav": nav,
                "suggestions": [{"label": "Open charts", "q": "open charts"},
                                {"label": "Show shareholding", "q": "show shareholding"},
                                {"label": "Go home", "q": "go home"}]}

    # compare intent, but could not match two stocks
    if cmp_syms is not None and len(cmp_syms) < 2:
        return {"answer": "To compare, give me two or three stocks — tickers work best, like “compare TCS vs INFY”, or open the Compare page and pick them from your stored stocks.",
                "term": None,
                "suggestions": [{"label": "Compare TCS vs INFY", "q": "compare TCS vs INFY"},
                                {"label": "Open compare page", "q": "open compare stocks"},
                                {"label": "Filter my stocks", "q": "open filter stocks"}]}

    # 0b) in-app model / abnormality bubble / momentum reading — answers come ONLY from
    #     the in-app rules and the model trained on stored data, never from an LLM.
    _wants_model = any(w in ql for w in ("model say", "model says", "what does the model", "momentum model",
                                          "the model", "model probability", "model predict", "model's probability",
                                          "model bubble", "probability bubble", "probability that", "the probability",
                                          "what is the probability", "probability of", "model think"))
    _wants_abn = any(w in ql for w in ("flagged", "why unusual", "why is it unusual", "why is it flagged",
                                        "red flag", "abnormalit", "bubble say", "bubble mean", "the bubble",
                                        "unusual reading", "unusualness"))
    _wants_mom = any(w in ql for w in ("momentum reading", "what is the momentum", "what's the momentum",
                                        "momentum now", "current momentum", "its momentum", "trend reading",
                                        "what is the trend", "what's the trend", "how is the trend"))
    _advice_words = ("should i", "buy or sell", "target price", "will it go up", "will it rise", "will it fall")
    if _wants_model and not any(w in ql for w in _advice_words):
        if not symbol:
            return {"answer": "Open a stock page first, then ask me again — the momentum model scores the stock you are looking at, using all the price history stored in ORBIT.",
                    "term": None,
                    "suggestions": [{"label": "Open TCS", "q": "open TCS"}, {"label": "Filter my stocks", "q": "open filter stocks"}]}
        try:
            from .momentum_model import momentum_model as _mm
            m = _mm(symbol)
        except Exception:
            m = {"available": False, "note": "The momentum model could not run right now."}
        if not m.get("available"):
            return {"answer": "The momentum model can't give a reading for %s yet: %s" % (symbol, m.get("note") or "not enough stored history."),
                    "term": None,
                    "suggestions": [{"label": "Why is it flagged unusual?", "q": "why is it flagged unusual"},
                                    {"label": "Open quant lab", "q": "open quant lab"}]}
        mi = m.get("model") or {}
        caveat = m.get("caveat") or ("On later dates the model never saw, it got %.1f%% right vs %.1f%% for always guessing the majority direction (%+.1f percentage points)."
                                      % (mi.get("test_hit_rate_pct", 0), mi.get("test_base_rate_pct", 0), mi.get("edge_pp", 0)))
        pushes = [("%s (%s)" % (i["label"], i["push"])) for i in (m.get("inputs") or [])[:4] if i.get("push") != "neutral"]
        ans = ("The ORBIT Momentum Model reads %s as “%s” — %.1f%% probability of being higher in about %d sessions. "
               "%s It was trained only on price history stored in ORBIT (%d examples from %d stocks). %s "
               "This is a research reading, not a forecast, not a guarantee and not advice."
               % (symbol, m.get("lean") or "—", m.get("probability_pct") or 0, m.get("horizon_sessions") or 20,
                  caveat, (m.get("trained_on") or {}).get("examples", 0), (m.get("trained_on") or {}).get("stocks", 0),
                  ("Biggest inputs: " + ", ".join(pushes) + ".") if pushes else "No input pushed strongly either way."))
        return {"answer": ans, "term": None,
                "suggestions": [{"label": "Why is it flagged unusual?", "q": "why is it flagged unusual"},
                                {"label": "What is the momentum?", "q": "what is the momentum?"},
                                {"label": "What is a Kalman filter?", "q": "What is a Kalman filter?"}]}
    if _wants_abn and not any(w in ql for w in ("open ", "show ", "go to", "take me")):
        if not symbol:
            return {"answer": "Open a stock page and I'll explain its abnormality bubble — the 9 transparent rules that check stored numbers for unusual readings. You can also say “open abnormality”.",
                    "term": None,
                    "suggestions": [{"label": "Open TCS", "q": "open TCS"}, {"label": "What does the model say?", "q": "what does the model say?"}]}
        try:
            from .abnormality import abnormality_report as _ar
            a = _ar(symbol)
        except Exception:
            a = {}
        if a.get("score") is None:
            return {"answer": "Not enough stored data to run the abnormality check on %s yet — only %s check(s) could run and at least 3 are needed. Store more statements and prices first." % (symbol, a.get("ran", 0)),
                    "term": None, "suggestions": [{"label": "Open quant lab", "q": "open quant lab"}]}
        flagged = [c for c in (a.get("checks") or []) if c.get("status") == "flag"]
        unk = [c for c in (a.get("checks") or []) if c.get("status") == "unknown"]
        if flagged:
            fl = "; ".join("%s: %s" % (c.get("title"), c.get("display")) for c in flagged[:6])
            msg = ("%s scores %d/100 on unusualness (“%s”) — %d of %d checks that ran were flagged: %s. "
                   "%d check(s) could not run because the stored data is missing. It is a look-closer aid built from stored data, "
                   "not a prediction of price moves and not advice."
                   % (symbol, a.get("score"), a.get("band") or "—", len(flagged), a.get("ran", 0), fl, len(unk)))
        else:
            msg = ("%s scores %d/100 on unusualness (“%s”). None of the %d checks that ran were flagged%s. "
                   "That means nothing looked out of the ordinary in the stored numbers — not that the stock is good or bad."
                   % (symbol, a.get("score"), a.get("band") or "—", a.get("ran", 0),
                      (" (%d check(s) could not run — data missing)" % len(unk)) if unk else ""))
        return {"answer": msg, "term": None,
                "suggestions": [{"label": "What does the model say?", "q": "what does the model say?"},
                                {"label": "What is the momentum?", "q": "what is the momentum?"}]}
    if _wants_mom and symbol:
        try:
            from .abnormality import _momentum as _mo
            from .quant import _series as _qs
            mo = _mo([c for _, c in _qs(symbol)])
        except Exception:
            mo = {}
        if mo.get("available"):
            comps = "; ".join("%s %s" % (c.get("label"), c.get("display")) for c in (mo.get("components") or [])[:5])
            return {"answer": "The momentum reading for %s is “%s” (score %s/100). Components: %s. It describes the trend in stored prices over the past months — it is not a forecast. For a model-based probability, ask “what does the model say?”."
                              % (symbol, mo.get("label"), mo.get("score"), comps),
                    "term": None,
                    "suggestions": [{"label": "What does the model say?", "q": "what does the model say?"},
                                    {"label": "Why is it flagged unusual?", "q": "why is it flagged unusual"}]}
        return {"answer": "Not enough stored price history to read momentum for %s yet. Store the stock first (💾 Store in Neon)." % symbol,
                "term": None, "suggestions": [{"label": "Open quant lab", "q": "open quant lab"}]}

    # advice questions are politely declined — ORBIT is research, not advice
    if _has(ql, "should i buy", "should i sell", "buy or sell", "is it a buy", "is it a sell",
            "target price", "will it go up", "will it rise", "will it fall", "multibagger", "recommend"):
        return {"answer": "I can't tell you whether to buy or sell — ORBIT only explains the numbers and never predicts prices. "
                          "I can explain any figure you see, how it is calculated and how it compares with the industry. "
                          "Try tapping a number, or ask me something like “What is ROE?”.",
                "term": None,
                "suggestions": [{"label": l, "q": qq} for l, qq in POPULAR_QUESTIONS]}

    # work out which term the question is about
    kind = "term"
    info = None
    if key:
        info = term_info(key, symbol, value, label)
        if info.get("kind") == "unknown" and not resolve(key):
            info = None
    if info is None:
        found = _find_terms(q)
        if found:
            info = term_info(found[0], symbol, None, None)
        elif key:
            info = term_info(key, symbol, value, label)

    if info is not None:
        answer = _term_summary(info, ql)
        suggestions = [
            {"label": "Is it good or bad?", "q": "Is " + (info.get("title") or "it") + " good or bad?"},
            {"label": "Industry average", "q": "What is the industry average for " + (info.get("title") or "it") + "?"},
            {"label": "How is it calculated?", "q": "How is " + (info.get("title") or "it") + " calculated?"},
        ]
        return {"answer": answer or "I don't have details on that yet.", "term": info, "suggestions": suggestions}

    # no term matched: try the block explainer topics by title words
    try:
        from .explain import TOPICS
        for k, t in TOPICS.items():
            title_words = [w for w in _re.split(r"[^a-z]+", (t.get("title") or "").lower()) if len(w) >= 4]
            if title_words and sum(1 for w in title_words if w in ql) >= 2:
                return {"answer": t.get("what", "") + " " + t.get("how", ""), "term": None,
                        "suggestions": [{"label": l, "q": qq} for l, qq in POPULAR_QUESTIONS]}
    except Exception:
        pass

    if q:
        msg = ("I couldn't find that in ORBIT's glossary. I only explain what ORBIT stores and displays, and I don't guess. "
               "Try a term like CAGR, P/E, ROE, operating margin, RSI, pivot, delivery %, or tap any number on the page.")
    else:
        msg = "Ask me about any figure on this page — for example “What is CAGR?” or “Is ROE good?”"
    return {"answer": msg, "term": None,
            "suggestions": [{"label": l, "q": qq} for l, qq in POPULAR_QUESTIONS]}
