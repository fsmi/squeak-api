-- UPGRADE SQL for 2026_11_24_1658-24267cacf93d_default_payout_payment_method

-- the default payout method is used to undo transactions paid using a payment method not capable of payout
ALTER TABLE payment_methods ADD COLUMN is_default_payout BOOLEAN NOT NULL DEFAULT 'f';
CREATE UNIQUE INDEX unique_default_payout_method on payment_methods(is_default_payout) WHERE is_default_payout;

