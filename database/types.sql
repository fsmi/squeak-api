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
