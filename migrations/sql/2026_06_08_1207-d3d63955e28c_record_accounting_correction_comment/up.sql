-- UPGRADE SQL for 2026_06_08_1207-d3d63955e28c_record_accounting_correction_comment

ALTER TABLE transactions ADD COLUMN comment TEXT NULL;