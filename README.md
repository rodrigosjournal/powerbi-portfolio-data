# Power BI portfolio data

Public economic data, fetched monthly by Python on GitHub Actions and read by Power BI as CSV files.
This repo feeds three reports: **Macro Monitor**, **Industry Monitor** and **Company Analyzer**.

## Files in `data/macro`

| File | One row per |
|---|---|
| `fact_macro.csv` | month and series |
| `fact_forecast.csv` | region, year and IMF WEO edition |
| `dim_series.csv` | series |
| `recessions.csv` | US recession |
| `refresh_log.csv` | source, for the last run |

## File in `data/industry`

`fact_industry.csv` has one row per quarter, industry and indicator:

- `growth`: real value added of the industry, % change from the previous quarter, annualised (BEA).
- `output_index`: level of output, first quarter of 2005 = 100, calculated by this project from the growth rates.
- `indicator` and `direction`: whether GDP growth, the 10-year Treasury yield (quarter average) or the WTI oil price (quarter average) was higher or lower than in the previous quarter.

The report compares the median growth in "Up" and "Down" quarters. The median is used so that the extreme quarters of 2020 do not decide the result. It shows what happened at the same time, not what caused it.

## File in `data/company`

`fact_company.csv` has one row per year, company and metric, for 25 companies in 5 industries. The list is in `config/companies.csv`. The numbers come from their annual reports (10-K) at the SEC.

- Return on equity = net margin x asset turnover x leverage (DuPont). It uses assets and equity at the end of the year.
- Free cash flow is operating cash flow minus capital spending.
- A financial year that ends in January 2026 is called 2025. A year that ends in June or later keeps its own year.
- Nvidia has no free cash flow before 2021, because the SEC data leaves out its capital spending for those years. The gap is left empty, not estimated.
- Only years that all companies have reported are included. If a company corrects an old number, the corrected number is used.

## Files in `data/asml`

- `fact_annual.csv`: one row per company and financial year (SEC).
- `fact_quarter.csv`: one row per ASML quarter: sales, orders until 2025, gross profit and net income (SEC).
- `fact_statement.csv`: one row per ASML quarter since 2022: costs, operating cash flow, capital spending and long-term payments in advance by customers (SEC).
- `fact_outlook.csv`: what ASML itself expects for sales and gross margin, one row per release and period (SEC).
- `fact_rate.csv`: German 10-year government bond yield, monthly average (ECB).

## Files in `data/pension`

Dutch pension funds in the old system, per quarter. Source: DNB Statistics API (CC BY 4.0). A daily job asks DNB if there is a new quarter.

## Files in `data/energy`

Dutch electricity, updated twice a day. Source: Energy-Charts API (CC BY 4.0).

- `price_YYYY.csv`: day-ahead price in EUR per MWh, before tax and supplier costs. One row per hour until 30 September 2025, one per 15 minutes since then; `interval_hours` gives the length. Tomorrow's prices are added in the afternoon.
- `production_YYYY.csv`: one row per hour with the electricity made per source and the demand, in MWh. An hour with a missing part is left empty.
- `latest.csv`: average price per kWh for each hour of today and tomorrow, for the phone page.
- `updated.csv`: when prices and production were last fetched without errors, and the last date they cover.
- `gaps.csv`: days with missing hours. Gaps are listed, never filled in.

`date` and `hour` are Dutch local time, so a day has 23 or 25 hours when the clock changes.

## Files in `data/filings`

Form 8-K reports of the last 12 months, for all companies on a US stock exchange that file their own annual report (10-K). Updated every day. Source: SEC EDGAR.

- `companies.csv`: one row per company, with its Fama-French industry (49 groups, from the SIC code). Funds and empty companies that look for a company to buy are left out.
- `reports_YYYY-MM.csv`: one row per report, with what happened in plain words.
- `problems_YYYY-MM.csv`: one row per report and kind of problem. The kinds are in `config/problems.csv`.
- `labels.csv`: what the text of a report says. The code of a report is not enough: a company also uses code 2.04 when it pays back a loan early by choice, and code 3.01 when it moves to another stock exchange. The rules are in `scripts/filing_rules.py`.

A delisting risk ends when the stock exchange later says that the rule is met again. A late report is a Form NT 10-K or NT 10-Q, or a letter from the exchange about it. Corrections made by hand, with the reason, are in `config/filing_corrections.csv`.

## Files in `data/savings`

For the Dutch Savings Monitor. Checked every day; the sources add one month at a time. `scripts/fetch_savings.py` collects the data and `scripts/savings.sql` (DuckDB) joins and checks it.

- `months.csv`: the months that every source has
- `products.csv`, `accounts.csv`: names of the 27 products, all prices together, and the 2 types of account
- `prices.csv`: consumer price index per product and month, 2025 = 100 (CBS table 86141NED)
- `interest.csv`: average savings interest of households per month (ECB), and what €1 has become since the first month
- `ecb.csv`: ECB deposit rate, average of each month, and the amount in savings accounts in million euros (DNB)
- `updated.csv`: when the data last changed, and the last month in the data

## Method

- History starts in January 2000. Dates are the first day of the month.
- Daily rates (fed funds, Treasury yields, ECB deposit rate) are averaged per month by this project. The unfinished current month is left out.
- Quarterly GDP growth is stored on the last month of the quarter.
- US CPI and unemployment have no value for October 2025, because the government shutdown stopped data collection. The gap is left empty, not estimated.
- From the WEO edition's own year onwards, IMF values are marked as forecasts.
- Recession dates follow the NBER, from peak to trough month. They are kept by hand in `config/recessions.csv`.
- If a source fails or its data looks wrong, the last good rows are kept and the run is marked as failed.

## Sources

- U.S. Bureau of Economic Analysis, NIPA table 1.1.1 and GDP by industry, table 9
- U.S. Bureau of Labor Statistics, CUUR0000SA0 and LNS14000000
- U.S. Department of the Treasury, daily par yield curve rates
- U.S. Securities and Exchange Commission (SEC), EDGAR company facts
- Kenneth R. French, Data Library: definitions of the 49 industry portfolios
- U.S. Energy Information Administration, WTI Cushing spot price
- Bank for International Settlements (BIS), effective exchange rates
- European Central Bank (ECB) and Eurostat, HICP, deposit facility rate and EUR/USD
- International Monetary Fund, World Economic Outlook, https://www.imf.org/external/datamapper
- De Nederlandsche Bank, Individual pension fund data (Quarter), table 8.18, https://www.dnb.nl/en/statistics/data-search/, CC BY 4.0. Values are not changed
- Energy-Charts, https://energy-charts.info: prices from Bundesnetzagentur | SMARD.de, production from energy-charts.info, both CC BY 4.0 (https://creativecommons.org/licenses/by/4.0). Production was averaged per hour by this project
- National Bureau of Economic Research (NBER), US business cycle dates
- Federal Reserve Bank of New York, effective federal funds rate (EFFR), https://www.newyorkfed.org/markets/reference-rates/effr

The EFFR data is subject to the Terms of Use posted at newyorkfed.org. The New York Fed is not responsible for publication of the EFFR data by this project, does not sanction or endorse any particular republication, and has no liability for your use.

None of these institutions endorses this project. Nothing here is investment advice.

## Run it yourself

Set `BEA_API_KEY` and `EIA_API_KEY` as environment variables (both free), then:

```
pip install -r requirements.txt
python scripts/fetch_macro.py
python scripts/fetch_industry.py
python scripts/fetch_company.py
python scripts/fetch_energy.py
python scripts/fetch_filings.py
```

Tests, no internet needed: `pip install pytest`, then `pytest`.
