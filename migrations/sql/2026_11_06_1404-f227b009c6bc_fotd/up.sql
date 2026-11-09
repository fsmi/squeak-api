-- UPGRADE SQL for 2026_11_06_1404-f227b009c6bc_fotd

CREATE INDEX transactions_timestamp ON transactions (timestamp);

CREATE OR REPLACE VIEW stats_transactions_by_user_daily AS
    SELECT username, DATE_TRUNC('day',timestamp)::date as day, SUM(value) as total
        FROM transactions 
        WHERE transaction_type IN ('exam_printed', 'donation')
        AND storno_id IS NULL
        GROUP BY username, day
        ORDER BY day ASC, total ASC;

CREATE OR REPLACE VIEW stats_transactions_by_user_weekly AS
    SELECT username, DATE_TRUNC('week',timestamp)::date as week, SUM(value) as total
        FROM transactions 
        WHERE transaction_type IN ('exam_printed', 'donation')
        AND storno_id IS NULL
        GROUP BY username, week
        ORDER BY week ASC, total ASC;

CREATE OR REPLACE VIEW stats_transactions_by_user_monthly AS
    SELECT username, DATE_TRUNC('month',timestamp)::date as month, SUM(value) as total
        FROM transactions 
        WHERE transaction_type IN ('exam_printed', 'donation')
        AND storno_id IS NULL
        GROUP BY username, month
        ORDER BY month ASC, total ASC;

CREATE OR REPLACE VIEW stats_transactions_by_user_yearly AS
    SELECT username, DATE_TRUNC('year',timestamp)::date as year, SUM(value) as total
        FROM transactions 
        WHERE transaction_type IN ('exam_printed', 'donation')
        AND storno_id IS NULL
        GROUP BY username, year
        ORDER BY year ASC, total ASC;

CREATE OR REPLACE VIEW stats_fotd AS
    SELECT username, total
        FROM stats_transactions_by_user_daily
        WHERE DATE_TRUNC('day',now())::date BETWEEN day AND day + '1 day'::interval;

CREATE OR REPLACE VIEW stats_fotw AS
    SELECT username, total
        FROM stats_transactions_by_user_weekly
        WHERE DATE_TRUNC('week',now())::date BETWEEN week AND week + '1 week'::interval;

CREATE OR REPLACE VIEW stats_fotm AS
    SELECT username, total
        FROM stats_transactions_by_user_monthly
        WHERE DATE_TRUNC('month',now())::date BETWEEN month AND month + '1 month'::interval;

CREATE OR REPLACE VIEW stats_foty AS
    SELECT username, total
        FROM stats_transactions_by_user_yearly
        WHERE DATE_TRUNC('year',now())::date BETWEEN year AND year + '1 year'::interval;