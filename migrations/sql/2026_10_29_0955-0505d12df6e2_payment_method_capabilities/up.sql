-- UPGRADE SQL for 2026_10_29_0955-0505d12df6e2_payment_method_capabilities
ALTER TABLE payment_methods ADD COLUMN can_payout BOOLEAN NOT NULL DEFAULT 'f';
ALTER TABLE payment_methods ADD COLUMN failure_prone BOOLEAN NOT NULL DEFAULT 'f';