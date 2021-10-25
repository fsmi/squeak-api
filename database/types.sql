CREATE TYPE order_state AS ENUM (
	'pending',
	'paid',
	'printed'
);

CREATE TYPE document_type AS ENUM (
	'written',
	'written_test',
	'oral',
	'oral_reexam'
);

CREATE TYPE rating AS ENUM (
	'neutral',
	'excellent',
	'needs_improvement'
);
