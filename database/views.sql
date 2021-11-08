CREATE VIEW uploads_unified AS
    SELECT upload_id, document_id, deposit_id, uploads.created,
        COALESCE(uploads.user_identifier, deposits.user_identifier) AS user_identifier
        FROM uploads
        LEFT OUTER JOIN deposits USING (deposit_id);
