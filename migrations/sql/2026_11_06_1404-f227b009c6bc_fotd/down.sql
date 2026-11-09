-- DOWNGRADE SQL for 2026_11_06_1404-f227b009c6bc_fotd

DROP VIEW stats_foty;
DROP VIEW stats_fotm;
DROP VIEW stats_fotw;
DROP VIEW stats_fotd;

DROP VIEW stats_transactions_by_user_yearly;
DROP VIEW stats_transactions_by_user_monthly;
DROP VIEW stats_transactions_by_user_weekly;
DROP VIEW stats_transactions_by_user_daily;

DROP INDEX transactions_timestamp;