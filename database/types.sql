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
