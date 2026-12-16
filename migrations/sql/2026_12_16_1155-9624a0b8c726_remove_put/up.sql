-- UPGRADE SQL for 2026_12_16_1155-9624a0b8c726_remove_put

CREATE OR REPLACE VIEW unhandled_failed_print_jobs AS 
    SELECT DISTINCT ON (print_jobs.print_job_id) print_jobs.* 
    FROM print_jobs
    INNER JOIN print_job_transactions pjt USING(print_job_id)
    WHERE (job_state = 'aborted' OR job_state = 'cancelled')
    AND NOT EXISTS(SELECT 1 FROM transactions WHERE storno_id = pjt.transaction_id );
DROP FUNCTION finalize_prepared_undo_transaction;
DROP TABLE print_jobs_undo_transactions;
DROP TABLE prepared_undo_transactions;