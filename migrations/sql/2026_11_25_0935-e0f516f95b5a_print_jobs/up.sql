-- UPGRADE SQL for 2026_11_25_0935-e0f516f95b5a_print_jobs

CREATE TYPE print_job_state AS ENUM (
    'unknown',
    'waiting',
    'pending',
    'held',
    'processing',
    'stopped',
    'cancelled',
    'aborted',
	'finished'
);

CREATE TABLE IF NOT EXISTS print_jobs (
    print_job_id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    job_state print_job_state DEFAULT 'waiting' NOT NULL,
    created TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    username TEXT REFERENCES users(username) NOT NULL,
    printer_id UUID REFERENCES printers(printer_id) NOT NULL,
    print_job_data TEXT 
);

CREATE TABLE IF NOT EXISTS print_job_transactions (
    print_job_id UUID REFERENCES print_jobs(print_job_id) NOT NULL,
    transaction_id int REFERENCES transactions(transaction_id) NOT NULL,
    PRIMARY KEY (print_job_id, transaction_id)
);

CREATE TABLE IF NOT EXISTS print_job_documents (
    print_job_id UUID REFERENCES print_jobs(print_job_id) NOT NULL,
    document_id UUID REFERENCES documents(document_id) NOT NULL,
    PRIMARY KEY (print_job_id, document_id)
);

CREATE TABLE IF NOT EXISTS prepared_undo_transactions (
    prepared_undo_transaction_id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    created_transaction int REFERENCES transactions(transaction_id),
    transaction_id int REFERENCES transactions(transaction_id) NOT NULL,
	value integer NOT NULL,
    taxes integer NOT NULL,
	transaction_type transaction_type NOT NULL,
	accounting_position_id uuid REFERENCES accounting_positions NOT NULL,
	payment_method_id uuid REFERENCES payment_methods,
	username text REFERENCES users,
    resolved boolean NOT NULL DEFAULT 'f'
);

CREATE OR REPLACE FUNCTION finalize_prepared_undo_transaction(
    put_id prepared_undo_transactions.prepared_undo_transaction_id%TYPE,
    new_undo_data hstore
) RETURNS transactions.transaction_id%TYPE AS $$
    DECLARE
        storno_transaction_id int;
        trans_id int;
    BEGIN
        SELECT put.transaction_id 
            FROM prepared_undo_transactions put
            WHERE put.prepared_undo_transaction_id = put_id
            INTO trans_id;
        INSERT INTO transactions (
                value, 
                taxes, 
                transaction_type, 
                accounting_position_id, 
                payment_method_id, 
                user_identifier, 
                username, 
                undo_data,
                storno_id
            )
            SELECT 
                put.value, 
                put.taxes, 
                put.transaction_type, 
                put.accounting_position_id,
                put.payment_method_id,
                t.user_identifier,
                put.username,
                new_undo_data,
                trans_id
            FROM prepared_undo_transactions put
            INNER JOIN transactions t USING (transaction_id)
            WHERE put.prepared_undo_transaction_id = put_id
            RETURNING transactions.transaction_id
            INTO storno_transaction_id;
        UPDATE prepared_undo_transactions 
            SET created_transaction = storno_transaction_id, resolved = 't'
            WHERE prepared_undo_transaction_id = put_id;
        -- UPDATE transactions 
        --     SET storno_id = storno_transaction_id 
        --     WHERE transactions.transaction_id = trans_id;
        RETURN storno_transaction_id;
    END;
$$ LANGUAGE plpgsql;

CREATE TABLE print_jobs_undo_transactions (
    print_job_id UUID REFERENCES print_jobs(print_job_id) NOT NULL,
    prepared_undo_transaction_id UUID REFERENCES prepared_undo_transactions(prepared_undo_transaction_id) NOT NULL,
    PRIMARY KEY(print_job_id, prepared_undo_transaction_id)
);

CREATE VIEW unhandled_failed_print_jobs AS 
    SELECT DISTINCT ON (print_jobs.print_job_id) print_jobs.* 
    FROM print_jobs
    INNER JOIN print_jobs_undo_transactions USING(print_job_id)
    INNER JOIN prepared_undo_transactions ut USING(prepared_undo_transaction_id)
    WHERE (job_state = 'aborted' OR job_state = 'cancelled')
    AND ut.created_transaction IS NULL
    AND resolved = 'f';