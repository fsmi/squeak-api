-- DOWNGRADE SQL for 2026_06_08_1207-d3d63955e28c_record_accounting_correction_comment

DROP VIEW transactions_net_val;
ALTER TABLE transactions DROP COLUMN comment;
CREATE OR REPLACE VIEW transactions_net_val AS
    SELECT get_net_value(value, taxes) AS net_value,
        -- a transaction is undone if there is another transaction with according storno_id
        EXISTS (
            SELECT storno_id FROM transactions AS t
            -- comparison should allow the DB to scan only recent transactions
            WHERE transactions.transaction_id < t.transaction_id
                AND transactions.transaction_id = t.storno_id
        ) AS undone,
        *
    FROM transactions;