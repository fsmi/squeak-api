-- DOWNGRADE SQL for 2026_10_29_0955-0505d12df6e2_payment_method_capabilities
ALTER TABLE payment_methods DROP COLUMN can_handle_negative;
ALTER TABLE payment_methods DROP COLUMN failure_prone;