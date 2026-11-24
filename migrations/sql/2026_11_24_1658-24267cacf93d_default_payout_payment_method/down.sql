-- DOWNGRADE SQL for 2026_11_24_1658-24267cacf93d_default_payout_payment_method

DROP INDEX unique_default_payout_method;
ALTER TABLE payment_methods DROP COLUMN is_default_payout;