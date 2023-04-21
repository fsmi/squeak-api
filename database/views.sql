CREATE VIEW documents_unified AS
    SELECT (num_pages > 0) AS file_exists, (published_on IS NOT NULL) AS public,
        -- Text column for full-text search.
        -- Note: The content of `data` is json-encoded, thus we use json-encoding for the complete result.
        -- This also allows to use ' "' (invalid sequence for a json string) as unmatchable separator.
        to_json(public_comment) || ' "' || exam_date || ' "' || semester || ' "' || array_to_string(avals(data), ' "') AS text, *
    FROM documents;


CREATE VIEW uploads_unified AS
    SELECT upload_id, document_id, deposit_id, state, uploads.created, deposit_available, reward_available,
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
