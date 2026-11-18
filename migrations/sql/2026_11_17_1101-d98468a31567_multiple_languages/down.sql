-- DOWNGRADE SQL for 2026_11_17_1101-d98468a31567_multiple_languages

DROP VIEW documents_unified;

BEGIN;
LOCK TABLE documents;
ALTER TABLE documents DISABLE TRIGGER ALL;
ALTER TABLE documents ADD COLUMN language varchar(16);
UPDATE documents SET language = languages[1];
ALTER TABLE documents ALTER COLUMN language SET NOT NULL;
ALTER TABLE documents DROP COLUMN languages;
ALTER TABLE documents ENABLE TRIGGER ALL;
END;

CREATE VIEW documents_unified AS
    SELECT (num_pages > 0) AS file_exists, (published_on IS NOT NULL) AS public,
        -- Text column for full-text search.
        -- Note: The content of `data` is json-encoded, thus we use json-encoding for the complete result.
        -- This also allows to use ' "' (invalid sequence for a json string) as unmatchable separator.
        to_json(public_comment) || ' "' || exam_date || ' "' || semester || ' "' || array_to_string(avals(data), ' "') AS text, *
    FROM documents;