-- UPGRADE SQL for 2026_06_11_0942-8f96e7696f64_information_banner

CREATE TYPE information_banner_type AS ENUM (
	'alert',
	'info',
    'maintenance'
);

CREATE TABLE IF NOT EXISTS information_banner (
	banner_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
    creation_time timestamp with time zone DEFAULT now() NOT NULL,
    start_time timestamp with time zone NOT NULL,
    end_time timestamp with time zone,
    visible_after timestamp with time zone,
    kind information_banner_type DEFAULT 'info' NOT NULL
);

CREATE TABLE IF NOT EXISTS information_banner_content (
	banner_id uuid REFERENCES information_banner NOT NULL,
    language_code varchar(16) NOT NULL,
    content TEXT,
    title TEXT NOT NULL,
    PRIMARY KEY (banner_id, language_code)
);