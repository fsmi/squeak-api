-- DOWNGRADE SQL for 2026_11_25_0935-e0f516f95b5a_print_jobs

DROP VIEW unhandled_failed_print_jobs;
DROP TABLE print_jobs_undo_transactions;
DROP FUNCTION finalize_prepared_undo_transaction;
DROP TABLE prepared_undo_transactions;
DROP TABLE print_job_documents;
DROP TABLE print_job_transactions;
DROP TABLE print_jobs;
DROP TYPE print_job_state;