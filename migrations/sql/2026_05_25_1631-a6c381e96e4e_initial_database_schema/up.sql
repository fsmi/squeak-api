-- UPGRADE SQL for 2026_05_25_1631-a6c381e96e4e_initial_database_schema

CREATE EXTENSION pgcrypto;
CREATE EXTENSION hstore;

CREATE TYPE order_state AS ENUM (
	'pending',
	'paid',
	'printed'
);

CREATE TYPE document_type AS ENUM (
	'written',
	'written_transcript',
	'written_mock',
	'oral',
	'oral_reexam'
);

CREATE TYPE rating AS ENUM (
	'neutral',
	'excellent',
	'needs_improvement'
);

CREATE TYPE upload_state AS ENUM (
	'pending',
	'approved',
	'rejected'
);

CREATE TYPE request_state AS ENUM (
	'new',
	'requested',
	'todo',
	'done',
	'rejected'
);

CREATE TYPE transaction_type AS ENUM (
	'exam_printed',
	'deposit_taken',
	'deposit_returned',
	'reward',
	'accounting_correction',
	'donation'
);

CREATE TABLE IF NOT EXISTS documents (
	document_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	-- Note: We explicitly allow exam dates in the future, because
	-- for some exams it might be useful to create the document beforehand.
	exam_date date NOT NULL,
	semester varchar(6) NOT NULL,
	language varchar(16) NOT NULL,
	public_comment text DEFAULT '' NOT NULL,
	internal_comment text DEFAULT '' NOT NULL,
	document_type document_type NOT NULL,
	-- num_pages must be zero exactly if no associated file exists for the document
	num_pages integer NOT NULL,
	published_on timestamp with time zone,
	downloadable boolean DEFAULT false NOT NULL,
	rating rating DEFAULT 'neutral' NOT NULL,
	last_updated timestamp with time zone DEFAULT now() NOT NULL,
	data hstore NOT NULL,
	-- The semester format is the year followed by either 'WS' or 'SS'.
	-- Note that this format allows lexicographical sorting.
	CONSTRAINT semester_format CHECK (semester SIMILAR TO '[0-9]{4}(W|S)S'),
	CONSTRAINT public_requires_file CHECK ((num_pages > 0) OR published_on IS NULL),
	CONSTRAINT valid_document CHECK (
		(document_type IN ('written', 'written_transcript', 'written_mock') AND
			(data ? 'solution' AND data->'solution' IN ('official', 'unofficial', 'none'))
		) OR
		(document_type IN ('oral', 'oral_reexam') AND NOT data ? 'solution')
	)
);

CREATE OR REPLACE FUNCTION document_check_validity() RETURNS trigger AS $$
	BEGIN
		IF NOT EXISTS (
			SELECT FROM document_lecture WHERE document_lecture.document_id = NEW.document_id
		) THEN
			RAISE EXCEPTION '[document_has_lecture] The inserted document with id % has no associated lecture.', NEW.document_id;
		END IF;
		IF NOT EXISTS (
			SELECT FROM document_examiner WHERE document_examiner.document_id = NEW.document_id
		) THEN
			RAISE EXCEPTION '[document_has_examiner] The inserted document with id % has no associated examiner.', NEW.document_id;
		END IF;
		IF EXISTS (
			SELECT FROM uploads WHERE uploads.document_id = NEW.document_id
		) AND NEW.num_pages = 0 THEN
			RAISE EXCEPTION '[upload_file_deleted] Tried to delete file of document with id %, although it is an upload.', NEW.document_id;
		END IF;

		-- In the following condition, it is not sufficient to instead check NEW.published_on!
		-- If a transaction involves multiple statements that update documents, an intermediate statement might
		-- trigger this although the document is not public after all updates are applied
		-- (NEW does not contain the value after committing, but the value after execution of the triggering statement).
		IF EXISTS (SELECT FROM documents WHERE documents.document_id = NEW.document_id AND documents.published_on IS NOT NULL) THEN
			IF EXISTS (SELECT FROM document_lecture
						JOIN lectures ON document_lecture.lecture_id = lectures.lecture_id
						WHERE document_id = NEW.document_id AND NOT lectures.validated) THEN
				RAISE EXCEPTION '[lecture_not_validated] Tried to make document with id % public, but has a non-validated lecture.', NEW.document_id;
			END IF;
			IF EXISTS (SELECT FROM document_examiner
						JOIN examiners ON document_examiner.examiner_id = examiners.examiner_id
						WHERE document_id = NEW.document_id AND NOT examiners.validated) THEN
				RAISE EXCEPTION '[examiner_not_validated] Tried to make document with id % public, but has a non-validated examiner.', NEW.document_id;
			END IF;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION document_check_update_validity() RETURNS trigger AS $$
	BEGIN
		IF NEW.published_on IS NOT NULL AND OLD.published_on IS NOT NULL AND NEW.published_on != OLD.published_on THEN
			RAISE EXCEPTION '[document_already_public] Tried to make document with id % public, but it is already public.', NEW.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER document_insert
	AFTER INSERT OR UPDATE ON documents INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION document_check_validity();

CREATE CONSTRAINT TRIGGER document_update
	AFTER UPDATE ON documents INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION document_check_update_validity();


CREATE TABLE IF NOT EXISTS orders (
	order_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	state order_state DEFAULT 'pending' NOT NULL,
	user_identifier varchar(255),
	created timestamp with time zone DEFAULT now() NOT NULL,
	last_updated timestamp with time zone DEFAULT now() NOT NULL,
	CONSTRAINT non_empty_identifier CHECK (user_identifier != '')
);

CREATE OR REPLACE FUNCTION order_has_document() RETURNS trigger AS $$
	BEGIN
		IF NOT EXISTS (
			SELECT FROM order_document WHERE order_document.order_id = NEW.order_id
		) THEN
			RAISE EXCEPTION '[order_has_document] The inserted order with id % has no associated document.', NEW.order_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER order_insert
	AFTER INSERT OR UPDATE ON orders INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION order_has_document();


CREATE TABLE IF NOT EXISTS deposits (
	deposit_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,

	-- order_id is intended for finding deposits that were created by a certain order.
	-- This is no necessary information, but can be useful for displaying deposits to users.
	-- Thus, setting order_id to NULL if the order is deleted is the correct behavior.
	order_id uuid REFERENCES orders ON DELETE SET NULL,
	user_identifier varchar(255) NOT NULL,
	created timestamp with time zone DEFAULT now() NOT NULL,
	value integer NOT NULL,
	comment text DEFAULT '' NOT NULL,
	-- A deleted deposit is not directly removed from the database, since we might need to
	-- restore it. Instead, it is marked by setting `deleted` to the current timestamp.
	deleted timestamp with time zone DEFAULT NULL,
	CONSTRAINT non_empty_identifier CHECK (user_identifier != '')
);

CREATE OR REPLACE FUNCTION deposit_has_lecture() RETURNS trigger AS $$
	BEGIN
		IF NOT EXISTS (
			SELECT FROM deposit_lecture WHERE deposit_lecture.deposit_id = NEW.deposit_id
		) THEN
			RAISE EXCEPTION '[deposit_has_lecture] The inserted deposit with id % has no associated lecture.', NEW.deposit_id;
		END IF;
		PERFORM upload_deposit_consistency();
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER deposit_insert
	AFTER INSERT OR UPDATE ON deposits INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION deposit_has_lecture();


CREATE TABLE IF NOT EXISTS users (
	-- username and display_name are provided by the auth provider (trusted),
	-- so we probably should not put a length limit on them
	username text PRIMARY KEY,
	display_name text NOT NULL,
	-- data that was stored by the client for this specific user (e.g. personal config)
	stored_data hstore NOT NULL DEFAULT '',
	last_login timestamp with time zone DEFAULT now() NOT NULL
);


CREATE TABLE IF NOT EXISTS uploads (
	upload_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	document_id uuid REFERENCES documents NOT NULL UNIQUE,

	-- An upload either:
	--     a) directly references the associated deposit
	--     b) is identified by a non-empty string (user_identifier)
	--     c) is anonymous (deposit_id and user_identifer are null)
	deposit_id uuid REFERENCES deposits ON DELETE SET NULL UNIQUE DEFAULT NULL,
	state upload_state DEFAULT 'pending' NOT NULL,
	user_identifier varchar(255),
	created timestamp with time zone DEFAULT now() NOT NULL,
	deposit_available boolean DEFAULT true NOT NULL,
	reward_available boolean DEFAULT true NOT NULL,
	assigned_user text REFERENCES users DEFAULT NULL,
	CONSTRAINT valid_upload CHECK (deposit_id IS NULL OR user_identifier IS NULL),
	CONSTRAINT non_empty_identifier CHECK (user_identifier != '')
);

CREATE OR REPLACE FUNCTION upload_check_validity() RETURNS trigger AS $$
	BEGIN
		IF NOT EXISTS (
			SELECT FROM documents
			WHERE documents.document_id = NEW.document_id AND documents.num_pages > 0
		) THEN
			RAISE EXCEPTION '[upload_has_file] The inserted upload with id % has no file.', NEW.upload_id;
		END IF;
		IF EXISTS (
			SELECT FROM exam_requests WHERE exam_requests.document_id = NEW.document_id
		) THEN
			RAISE EXCEPTION '[upload_exam_request_collision] Document with id % already belongs to an exam request.', NEW.document_id;
		END IF;
		PERFORM upload_deposit_consistency();
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER upload_insert
	AFTER INSERT OR UPDATE ON uploads INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION upload_check_validity();

CREATE OR REPLACE FUNCTION upload_deposit_consistency() RETURNS void AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM uploads JOIN deposits ON uploads.deposit_id = deposits.deposit_id
			WHERE uploads.deposit_available = (deposits.deleted is not NULL)
		) THEN
			RAISE EXCEPTION '[upload_deposit_consistency] The deposit of the upload is (not) available although it is (not) deleted.';
		END IF;
	END;
$$ LANGUAGE plpgsql;


CREATE TABLE IF NOT EXISTS exam_requests (
	request_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	document_id uuid REFERENCES documents NOT NULL UNIQUE,
	state request_state DEFAULT 'new' NOT NULL,
	created timestamp with time zone DEFAULT now() NOT NULL,
	assigned_user text REFERENCES users DEFAULT NULL
);

CREATE OR REPLACE FUNCTION exam_request_check_validity() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM uploads WHERE uploads.document_id = NEW.document_id
		) THEN
			RAISE EXCEPTION '[upload_exam_request_collision] Document with id % already belongs to an upload.', NEW.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER exam_request_insert
	AFTER INSERT OR UPDATE ON exam_requests INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION exam_request_check_validity();


CREATE TABLE IF NOT EXISTS faculties (
	faculty_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	name varchar(255) NOT NULL UNIQUE,
	CONSTRAINT non_empty_name CHECK (name != '')
);


CREATE OR REPLACE FUNCTION do_not_invalidate() RETURNS trigger AS $$
	BEGIN
		IF OLD.validated AND NOT NEW.validated THEN
			RAISE EXCEPTION '[invalidated] Lectures or examiners can not be invalidated.';
			-- Note: Otherwise we would need to check that the invalidated lecture/examiner
			-- does not belong to any public document.
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE TABLE IF NOT EXISTS lectures (
	lecture_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	name varchar(255) NOT NULL UNIQUE,
	comment text DEFAULT '' NOT NULL,
	validated boolean DEFAULT false NOT NULL,
	faculty_id uuid REFERENCES faculties NOT NULL,
	CONSTRAINT non_empty_name CHECK (name != '')
);

CREATE CONSTRAINT TRIGGER lectures_invalidate
	AFTER UPDATE ON lectures FOR EACH ROW
	EXECUTE FUNCTION do_not_invalidate();

CREATE OR REPLACE FUNCTION no_duplicate_name() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM lectures JOIN lecture_alias ON lectures.name = lecture_alias.alias
		) THEN
			RAISE EXCEPTION '[duplicate_lecture_name] Name collision between lecture and alias.';
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER lectures_insert
	AFTER INSERT OR UPDATE ON lectures INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION no_duplicate_name();


CREATE TABLE IF NOT EXISTS examiners (
	examiner_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	name varchar(255) NOT NULL,
	prename varchar(255) DEFAULT '' NOT NULL,
	institute varchar(255) DEFAULT '' NOT NULL,
	validated boolean DEFAULT false NOT NULL,
	UNIQUE(name, prename, institute),
	CONSTRAINT non_empty_name CHECK (name != '')
);

CREATE CONSTRAINT TRIGGER examiners_invalidate
	AFTER UPDATE ON examiners FOR EACH ROW
	EXECUTE FUNCTION do_not_invalidate();


CREATE TABLE IF NOT EXISTS deposit_lecture (
	deposit_id uuid REFERENCES deposits,
	lecture_id uuid REFERENCES lectures,
	PRIMARY KEY (deposit_id, lecture_id)
);

CREATE OR REPLACE FUNCTION deposit_deleted_or_has_lecture() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM deposits WHERE deposits.deposit_id = OLD.deposit_id
		) AND NOT EXISTS (
			SELECT FROM deposit_lecture WHERE deposit_lecture.deposit_id = OLD.deposit_id
		)
		THEN
			RAISE EXCEPTION '[deposit_lecture_deleted] Tried to remove last lecture for deposit with id %.', OLD.deposit_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER deposit_lecture_delete
	AFTER DELETE ON deposit_lecture INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION deposit_deleted_or_has_lecture();


CREATE TABLE IF NOT EXISTS document_lecture (
	document_id uuid REFERENCES documents,
	lecture_id uuid REFERENCES lectures,
	PRIMARY KEY (document_id, lecture_id)
);

CREATE OR REPLACE FUNCTION document_deleted_or_has_lecture() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM documents WHERE documents.document_id = OLD.document_id
		) AND NOT EXISTS (
			SELECT FROM document_lecture WHERE document_lecture.document_id = OLD.document_id
		)
		THEN
			RAISE EXCEPTION '[document_lecture_deleted] Tried to remove last lecture for document with id %.', OLD.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER document_lecture_delete
	AFTER DELETE ON document_lecture INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION document_deleted_or_has_lecture();

CREATE OR REPLACE FUNCTION lecture_is_validated() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM documents
			WHERE documents.document_id = NEW.document_id AND documents.published_on IS NOT NULL
		) AND EXISTS (
			SELECT FROM lectures
			WHERE lectures.lecture_id = NEW.lecture_id AND NOT lectures.validated
		)
		THEN
			RAISE EXCEPTION '[lecture_not_validated] Tried to add non-validated lecture % to public document %.', NEW.lecture_id, NEW.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER document_lecture_insert
	AFTER INSERT OR UPDATE ON document_lecture INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION lecture_is_validated();


CREATE TABLE IF NOT EXISTS document_examiner (
	document_id uuid REFERENCES documents,
	examiner_id uuid REFERENCES examiners,
	PRIMARY KEY (document_id, examiner_id)
);

CREATE OR REPLACE FUNCTION document_deleted_or_has_examiner() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM documents WHERE documents.document_id = OLD.document_id
		) AND NOT EXISTS (
			SELECT FROM document_examiner WHERE document_examiner.document_id = OLD.document_id
		)
		THEN
			RAISE EXCEPTION '[document_examiner_deleted] Tried to remove last examiner for document with id %.', OLD.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER document_examiner_delete
	AFTER DELETE ON document_examiner INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION document_deleted_or_has_examiner();

CREATE OR REPLACE FUNCTION examiner_is_validated() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM documents
			WHERE documents.document_id = NEW.document_id AND documents.published_on IS NOT NULL
		) AND EXISTS (
			SELECT FROM examiners
			WHERE examiners.examiner_id = NEW.examiner_id AND NOT examiners.validated
		)
		THEN
			RAISE EXCEPTION '[examiner_not_validated] Tried to add non-validated examiner % to public document %.', NEW.examiner_id, NEW.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER document_examiner_insert
	AFTER INSERT OR UPDATE ON document_examiner INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION examiner_is_validated();


CREATE TABLE IF NOT EXISTS lecture_alias (
	lecture_id uuid REFERENCES lectures,
	alias varchar(255) UNIQUE,
	PRIMARY KEY (lecture_id, alias),
	CONSTRAINT non_empty_alias CHECK (alias != '')
);

CREATE CONSTRAINT TRIGGER lecture_alias_insert
	AFTER INSERT OR UPDATE ON lecture_alias INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION no_duplicate_name();


CREATE TABLE IF NOT EXISTS order_document (
	order_id uuid REFERENCES orders,
	document_id uuid REFERENCES documents,
	PRIMARY KEY (order_id, document_id)
);

CREATE OR REPLACE FUNCTION order_deleted_or_has_document() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM orders WHERE orders.order_id = OLD.order_id
		) AND NOT EXISTS (
			SELECT FROM order_document WHERE order_document.order_id = OLD.order_id
		)
		THEN
			RAISE EXCEPTION '[order_document_deleted] Tried to remove last document for order with id %.', OLD.order_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER order_document_delete
	AFTER DELETE ON order_document INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION order_deleted_or_has_document();


CREATE TABLE IF NOT EXISTS printers (
	printer_id uuid PRIMARY KEY,
	display_name varchar(255) NOT NULL UNIQUE,
	data hstore NOT NULL
);


CREATE TABLE IF NOT EXISTS accounting_positions (
	accounting_position_id uuid PRIMARY KEY,
	name varchar(255) NOT NULL UNIQUE,
	data hstore NOT NULL
);

CREATE TABLE IF NOT EXISTS payment_methods (
	payment_method_id uuid PRIMARY KEY,
	name varchar(255) NOT NULL UNIQUE,
	is_default boolean NOT NULL,
	data hstore NOT NULL
);
CREATE UNIQUE INDEX unique_default_payment_method on payment_methods(is_default) WHERE is_default;


CREATE TABLE IF NOT EXISTS accounting_position_payment_method (
	accounting_position_id uuid REFERENCES accounting_positions,
	payment_method_id uuid REFERENCES payment_methods,
	PRIMARY KEY(accounting_position_id, payment_method_id)
);

CREATE TABLE IF NOT EXISTS printer_accounting_position(
	printer_id uuid REFERENCES printers,
	accounting_position_id uuid REFERENCES accounting_positions,
	PRIMARY KEY (printer_id, accounting_position_id)
);


CREATE TABLE IF NOT EXISTS transactions (
	transaction_id serial PRIMARY KEY,
	public_id uuid UNIQUE DEFAULT gen_random_uuid (),
	timestamp timestamp with time zone DEFAULT now() NOT NULL,
	value integer NOT NULL,
	-- Taxes are specified in the database as tenth percent, i.e. 7% = 70.
	-- We save the pre-tax value and calculate the net value from it.
	taxes integer NOT NULL,
	transaction_type transaction_type NOT NULL,
	accounting_position_id uuid REFERENCES accounting_positions NOT NULL,
	payment_method_id uuid REFERENCES payment_methods,
	-- identifier of the associated order/deposit
	user_identifier varchar(255),
	-- username of the person that performed the transaction (not the customer!)
	username text REFERENCES users,
	storno_id int REFERENCES transactions UNIQUE,
	undo_data hstore NOT NULL,
	CONSTRAINT non_empty_identifier CHECK (user_identifier != ''),
	CONSTRAINT storno_must_be_backwards CHECK(storno_id IS NULL OR storno_id < transaction_id)
);

CREATE OR REPLACE FUNCTION transaction_updated_or_deleted() RETURNS trigger AS $$
	BEGIN
		RAISE EXCEPTION '[transaction_updated_or_deleted] Tried to modify or delete a transaction.';
	END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER transactions_update_or_delete
	AFTER UPDATE OR DELETE ON transactions
	EXECUTE FUNCTION transaction_updated_or_deleted();


CREATE TABLE IF NOT EXISTS billing_points (
	billing_point_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	accounting_position_id uuid REFERENCES accounting_positions NOT NULL,
	newest_transaction int REFERENCES transactions, -- NULL if no transaction exists yet
	timestamp timestamp with time zone DEFAULT now() NOT NULL
);

-- CREATE INDEX ON billing_points (newest_transaction);

CREATE OR REPLACE FUNCTION billing_points_correct_order() RETURNS trigger AS $$
	BEGIN
		IF EXISTS (
			SELECT FROM billing_points
			WHERE billing_points.accounting_position_id = NEW.accounting_position_id AND (
				(billing_points.timestamp < NEW.timestamp AND billing_points.newest_transaction > NEW.newest_transaction) OR
				(billing_points.timestamp > NEW.timestamp AND billing_points.newest_transaction IS NULL) OR
				(billing_points.timestamp > NEW.timestamp AND billing_points.newest_transaction < NEW.newest_transaction)
			))
		THEN
			RAISE EXCEPTION '[billing_points_incorrect_order] Billing point with newer timestamp has older transaction.';
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER billing_points_insert_or_update
	AFTER INSERT OR UPDATE ON billing_points
	EXECUTE FUNCTION billing_points_correct_order();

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
