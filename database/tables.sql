CREATE TABLE IF NOT EXISTS documents (
	document_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	exam_date timestamp with time zone NOT NULL,
	semester varchar(6) NOT NULL,
	public_comment text DEFAULT '' NOT NULL,
	internal_comment text DEFAULT '' NOT NULL,
	document_type document_type NOT NULL,
	filename varchar(255) NOT NULL,
	num_pages integer NOT NULL,
	published_on timestamp with time zone,
	downloadable boolean DEFAULT false NOT NULL,
	rating rating DEFAULT 'neutral' NOT NULL,
	last_updated timestamp with time zone DEFAULT now() NOT NULL,
	data hstore NOT NULL
);

CREATE OR REPLACE FUNCTION document_has_lecture_and_examiner() RETURNS trigger AS $$
	BEGIN
		IF NOT EXISTS (
			SELECT FROM document_lecture WHERE document_lecture.document_id = NEW.document_id
		) THEN
			RAISE EXCEPTION 'The inserted document with id % has no associated lecture.', NEW.document_id;
		END IF;
		IF NOT EXISTS (
			SELECT FROM document_examiner WHERE document_examiner.document_id = NEW.document_id
		) THEN
			RAISE EXCEPTION 'The inserted document with id % has no associated examiner.', NEW.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER document_insert
	AFTER INSERT OR UPDATE ON documents INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION document_has_lecture_and_examiner();


CREATE TABLE IF NOT EXISTS faculties (
	faculty_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	name varchar(255) NOT NULL
);


CREATE TABLE IF NOT EXISTS lectures (
	lecture_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	name varchar(255) NOT NULL,
	comment text DEFAULT '' NOT NULL,
	faculty_id uuid REFERENCES faculties NOT NULL
);


CREATE TABLE IF NOT EXISTS examiners (
	examiner_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
	name varchar(255) NOT NULL
);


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
			RAISE EXCEPTION 'Tried to remove last lecture for document with id %.', OLD.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER document_lecture_delete
	AFTER DELETE ON document_lecture INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION document_deleted_or_has_lecture();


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
			RAISE EXCEPTION 'Tried to remove last examiner for document with id %.', OLD.document_id;
		END IF;
		RETURN NEW;
	END;
$$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER document_examiner_delete
	AFTER DELETE ON document_examiner INITIALLY DEFERRED
	FOR EACH ROW
	EXECUTE FUNCTION document_deleted_or_has_examiner();


CREATE TABLE IF NOT EXISTS lecture_alias (
	lecture_id uuid REFERENCES lectures,
	alias varchar(255),
	PRIMARY KEY (lecture_id, alias)
);
