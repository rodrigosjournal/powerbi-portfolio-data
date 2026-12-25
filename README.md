# Power BI portfolio data

Public economic data, fetched monthly by Python on GitHub Actions and read by Power BI as CSV files.
This repo feeds the **Macro Monitor** and **Industry Monitor** reports. Company Analyzer will follow.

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
- U.S. Energy Information Administration, WTI Cushing spot price
- Bank for International Settlements (BIS), effective exchange rates
- European Central Bank (ECB) and Eurostat, HICP, deposit facility rate and EUR/USD
- International Monetary Fund, World Economic Outlook, https://www.imf.org/external/datamapper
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
```

Tests, no internet needed: `pip install pytest`, then `pytest`.
