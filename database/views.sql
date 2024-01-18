CREATE VIEW documents_unified AS
    SELECT (num_pages > 0) AS file_exists, (published_on IS NOT NULL) AS public,
        -- Text column for full-text search.
        -- Note: The content of `data` is json-encoded, thus we use json-encoding for the complete result.
        -- This also allows to use ' "' (invalid sequence for a json string) as unmatchable separator.
        to_json(public_comment) || ' "' || exam_date || ' "' || semester || ' "' || array_to_string(avals(data), ' "') AS text, *
    FROM documents;


CREATE VIEW uploads_unified AS
    SELECT upload_id, document_id, deposit_id, state, uploads.created, deposit_available, reward_available, assigned_user,
        COALESCE(uploads.user_identifier, deposits.user_identifier) AS user_identifier
        FROM uploads
        LEFT OUTER JOIN deposits USING (deposit_id);


CREATE VIEW active_deposits AS
    SELECT * FROM deposits WHERE deposits.deleted IS NULL;


CREATE VIEW order_lecture AS
    SELECT DISTINCT order_id, lecture_id
    FROM order_document
    JOIN document_lecture USING(document_id);


CREATE VIEW order_examiner AS
    SELECT DISTINCT order_id, examiner_id
    FROM order_document
    JOIN document_examiner USING(document_id);


CREATE VIEW upload_lecture AS
    SELECT DISTINCT upload_id, lecture_id
    FROM uploads
    JOIN document_lecture USING(document_id);


CREATE OR REPLACE FUNCTION get_net_value(value int, taxes int) RETURNS int AS $$
	BEGIN
	    RETURN CAST(
            ROUND( CAST( 1000 * value AS decimal(12, 3) ) / (1000 + taxes) )
            AS int
        );
	END;
$$ LANGUAGE plpgsql;

CREATE VIEW transactions_net_val AS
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


-- utility function to simplify finding the transactions that belong to a billing point
-- Note: Mapping the transactiosn for all billing points with a view could be expensive
-- if not done well, so we avoid that.
CREATE OR REPLACE FUNCTION get_transactions_for_billing_point(bp_id uuid) RETURNS SETOF int AS $$
    DECLARE
	    accounting_position uuid;
        transactions_end int;
        transactions_start int;
	BEGIN
	    SELECT accounting_position_id, COALESCE(newest_transaction, 0) INTO accounting_position, transactions_end
            FROM billing_points
            WHERE billing_points.billing_point_id = bp_id;
	    SELECT newest_transaction INTO transactions_start
            FROM billing_points
            WHERE billing_points.accounting_position_id = accounting_position AND
                  billing_points.newest_transaction <= transactions_end AND
                  billing_points.billing_point_id != bp_id;
        -- coalesce in select does not work for empty query
        SELECT COALESCE(transactions_start, 0) INTO transactions_start;
        RETURN QUERY (
            SELECT transactions.transaction_id
            FROM transactions
            WHERE transactions.accounting_position_id = accounting_position AND
                  transactions.transaction_id > transactions_start AND
                  transactions.transaction_id <= transactions_end
        );
        RETURN;
	END;
$$ LANGUAGE plpgsql;
