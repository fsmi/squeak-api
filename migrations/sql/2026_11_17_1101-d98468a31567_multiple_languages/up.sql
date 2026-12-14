-- UPGRADE SQL for 2026_11_17_1101-d98468a31567_multiple_languages

BEGIN;
DROP VIEW documents_unified;

LOCK TABLE documents;
ALTER TABLE documents DISABLE TRIGGER document_insert;
ALTER TABLE documents DISABLE TRIGGER document_update;
ALTER TABLE documents ADD COLUMN languages varchar(16)[] NOT NULL DEFAULT ARRAY[]::varchar(16)[];
UPDATE documents SET languages = ARRAY[language];
ALTER TABLE documents DROP COLUMN language;
ALTER TABLE documents ENABLE TRIGGER document_insert;
ALTER TABLE documents ENABLE TRIGGER document_update;

CREATE VIEW documents_unified AS
    SELECT (num_pages > 0) AS file_exists, (published_on IS NOT NULL) AS public,
        -- Text column for full-text search.
        -- Note: The content of `data` is json-encoded, thus we use json-encoding for the complete result.
        -- This also allows to use ' "' (invalid sequence for a json string) as unmatchable separator.
        to_json(public_comment) || ' "' || exam_date || ' "' || semester || ' "' || array_to_string(avals(data), ' "') AS text, *
    FROM documents;
END;
