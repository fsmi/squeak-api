-- UPGRADE SQL for 2026_07_02_1315-fd97ba6b7a88_initial_studi_portal

CREATE TABLE IF NOT EXISTS customers (
	customer_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
    identifier VARCHAR(128) NOT NULL UNIQUE,
    -- data that was stored by the client for this specific user (e.g. personal config)
	stored_data hstore NOT NULL DEFAULT '',
	last_login timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_own_upload_mapping (
    customer_id uuid REFERENCES customers(customer_id) NOT NULL,
    upload_id uuid REFERENCES uploads(upload_id) NOT NULL,
    PRIMARY KEY (customer_id, upload_id)
);

CREATE TABLE IF NOT EXISTS customer_order_mapping (
    customer_id uuid REFERENCES customers(customer_id) NOT NULL,
    order_id uuid REFERENCES orders(order_id) NOT NULL,
    PRIMARY KEY (customer_id, order_id)
);

CREATE TABLE IF NOT EXISTS customer_order_history (
    order_history_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
    customer_id uuid REFERENCES customers(customer_id) NOT NULL,
    document_id uuid REFERENCES documents NULL,
    upload_id uuid REFERENCES uploads(upload_id) NULL,
    semester VARCHAR(6) NOT NULL,
    pages INT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_transactions_mapping (
    customer_id uuid REFERENCES customers(customer_id) NOT NULL,
    transaction_id int REFERENCES transactions(transaction_id) NOT NULL,
    PRIMARY KEY (customer_id, transaction_id)
);

CREATE TABLE IF NOT EXISTS customer_order_history_lectures (
    order_history_id uuid REFERENCES customer_order_history(order_history_id) NOT NULL,
    lecture_id uuid REFERENCES lectures(lecture_id) NULL,
    lecture_name TEXT NOT NULL,
    PRIMARY KEY (order_history_id, lecture_name)
);

CREATE TABLE IF NOT EXISTS customer_order_history_examiners (
    order_history_id uuid REFERENCES customer_order_history(order_history_id) NOT NULL,
    examiners_id uuid REFERENCES examiners(examiner_id) NULL,
    examiner_name TEXT NOT NULL,
    PRIMARY KEY (order_history_id, examiner_name)
);