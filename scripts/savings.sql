-- Dutch Savings Monitor: turns the raw answers of CBS, ECB and DNB into small tables for Power BI (DuckDB SQL).
-- Input tables: raw_products, raw_prices (key, period, cpi), raw_interest (account_no, period, rate),
--               raw_ecb (day, rate), raw_amount (day, eur_million)

-- Only months that every source has, so that a report never compares different months
CREATE TABLE months AS
WITH prices AS (
  SELECT strptime(replace(p.period, 'MM', '-') || '-01', '%Y-%m-%d')::DATE AS month
  FROM raw_prices p
  JOIN raw_products r ON r.cbs_key = p.key
  WHERE p.period LIKE '%MM%' AND p.cpi IS NOT NULL
  GROUP BY 1
  HAVING count(DISTINCT p.key) = (SELECT count(*) FROM raw_products)
),
interest AS (
  SELECT (period || '-01')::DATE AS month
  FROM raw_interest
  GROUP BY 1
  HAVING count(DISTINCT account_no) = (SELECT count(DISTINCT account_no) FROM raw_interest)
),
amounts AS (SELECT DISTINCT date_trunc('month', day)::DATE AS month FROM raw_amount),
ecb AS (SELECT DISTINCT date_trunc('month', day)::DATE AS month FROM raw_ecb)
SELECT month, year(month) AS year
FROM prices JOIN interest USING (month) JOIN amounts USING (month) JOIN ecb USING (month)
ORDER BY month;

CREATE TABLE prices AS
SELECT m.month, r.product_no, p.cpi
FROM raw_prices p
JOIN raw_products r ON r.cbs_key = p.key
JOIN months m ON strftime(m.month, '%YMM%m') = replace(p.period, '-', 'MM')
ORDER BY r.product_no, m.month;

-- growth: what 1 euro in the first month has become, with interest added every month
CREATE TABLE interest AS
SELECT
  m.month,
  i.account_no,
  i.rate,
  exp(sum(CASE WHEN m.month = (SELECT min(month) FROM months) THEN 0 ELSE ln(1 + i.rate / 1200) END)
    OVER (PARTITION BY i.account_no ORDER BY m.month)) AS growth
FROM raw_interest i
JOIN months m ON m.month = (i.period || '-01')::DATE
ORDER BY i.account_no, m.month;

-- The ECB rate can change during a month: take the average of all days
CREATE TABLE ecb AS
SELECT m.month, round(avg(e.rate), 2) AS ecb_rate, any_value(a.eur_million) AS savings_million
FROM months m
JOIN raw_ecb e ON date_trunc('month', e.day) = m.month
JOIN raw_amount a ON date_trunc('month', a.day) = m.month
GROUP BY m.month
ORDER BY m.month;

-- Every row here is a problem. The job stops when there is one
CREATE TABLE problems AS
SELECT 'a month is missing' AS problem, month::VARCHAR AS detail
FROM (SELECT month, lag(month) OVER (ORDER BY month) AS before FROM months)
WHERE before IS NOT NULL AND month <> before + INTERVAL 1 MONTH
UNION ALL
SELECT 'not every product has a price', month::VARCHAR FROM prices
GROUP BY month HAVING count(*) <> (SELECT count(*) FROM raw_products)
UNION ALL
SELECT 'price jumps more than 60% in a month', product_no || ' ' || month
FROM (SELECT *, cpi / lag(cpi) OVER (PARTITION BY product_no ORDER BY month) AS step FROM prices)
WHERE step NOT BETWEEN 0.4 AND 1.6 OR cpi <= 0
UNION ALL
SELECT 'interest looks wrong', account_no || ' ' || month FROM interest WHERE rate NOT BETWEEN -1 AND 10
UNION ALL
SELECT 'ECB rate looks wrong', month::VARCHAR FROM ecb WHERE ecb_rate NOT BETWEEN -2 AND 10
UNION ALL
SELECT 'savings amount looks wrong', month::VARCHAR FROM ecb WHERE savings_million NOT BETWEEN 100000 AND 2000000
UNION ALL
SELECT 'the same month appears twice', month::VARCHAR FROM ecb GROUP BY month HAVING count(*) > 1;
