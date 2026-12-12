-- UPGRADE SQL for 2026_12_10_0830-2fa4b10d19bb_initial_studi_portal

CREATE TYPE user_role AS ENUM (
    'clerk',
    'customer'
);

ALTER TABLE users ADD COLUMN role text NULL;
UPDATE users SET role = 'clerk';
ALTER TABLE users ALTER COLUMN role SET NOT NULL;
ALTER TABLE users ADD COLUMN provider TEXT NULL;

ALTER TABLE users ADD COLUMN user_id uuid DEFAULT gen_random_uuid();
ALTER TABLE users RENAME COLUMN username TO identifier;
ALTER TABLE users ADD CONSTRAINT users_identifier_key UNIQUE (identifier);
ALTER TABLE users ALTER COLUMN display_name DROP NOT NULL;

-- DROP old foreign key references
ALTER TABLE uploads DROP CONSTRAINT uploads_assigned_user_fkey;
ALTER TABLE exam_requests DROP CONSTRAINT exam_requests_assigned_user_fkey;
ALTER TABLE transactions DROP CONSTRAINT transactions_username_fkey;
ALTER TABLE print_jobs DROP CONSTRAINT print_jobs_username_fkey;
ALTER TABLE prepared_undo_transactions DROP CONSTRAINT prepared_undo_transactions_username_fkey;

-- New primary key
ALTER TABLE users DROP CONSTRAINT users_pkey;

-- restore old foreign key references
ALTER TABLE users ADD CONSTRAINT users_pkey PRIMARY KEY (user_id);
ALTER TABLE uploads ADD CONSTRAINT uploads_assigned_user_fkey FOREIGN KEY (assigned_user) REFERENCES users(identifier);
ALTER TABLE exam_requests ADD CONSTRAINT exam_requests_assigned_user_fkey FOREIGN KEY (assigned_user) REFERENCES users(identifier);
ALTER TABLE transactions ADD CONSTRAINT transactions_username_fkey FOREIGN KEY (username) REFERENCES users(identifier);
ALTER TABLE print_jobs ADD CONSTRAINT print_jobs_username_fkey FOREIGN KEY (username) REFERENCES users(identifier);
ALTER TABLE prepared_undo_transactions ADD CONSTRAINT prepared_undo_transactions_username_fkey FOREIGN KEY (username) REFERENCES users(identifier);

CREATE TABLE IF NOT EXISTS user_own_upload_mapping (
    user_id uuid REFERENCES users(user_id) ON DELETE CASCADE NOT NULL,
    upload_id uuid REFERENCES uploads(upload_id) ON DELETE CASCADE NOT NULL,
    PRIMARY KEY (user_id, upload_id)
);

CREATE TABLE IF NOT EXISTS user_order_mapping (
    user_id uuid REFERENCES users(user_id) ON DELETE CASCADE NOT NULL,
    order_id uuid REFERENCES orders(order_id) ON DELETE CASCADE NOT NULL,
    PRIMARY KEY (user_id, order_id)
);

CREATE TABLE IF NOT EXISTS user_order_history (
    order_history_id uuid DEFAULT gen_random_uuid () PRIMARY KEY,
    user_id uuid REFERENCES users(user_id) NOT NULL,
    document_id uuid REFERENCES documents NULL,
    semester VARCHAR(6) NOT NULL,
    pages INT NOT NULL,
    bought_on timestamp NOT NULL,
    tag VARCHAR(255) NOT NULL
);

CREATE TABLE IF NOT EXISTS user_transactions_mapping (
    user_id uuid REFERENCES users(user_id) ON DELETE CASCADE NOT NULL,
    transaction_id uuid REFERENCES transactions(public_id) NOT NULL,
    PRIMARY KEY (user_id, transaction_id)
);

CREATE TABLE IF NOT EXISTS user_order_history_lectures (
    order_history_id uuid REFERENCES user_order_history(order_history_id) ON DELETE CASCADE NOT NULL,
    lecture_name TEXT NOT NULL,
    PRIMARY KEY (order_history_id, lecture_name)
);

CREATE TABLE IF NOT EXISTS user_order_history_examiners (
    order_history_id uuid REFERENCES user_order_history(order_history_id) ON DELETE CASCADE NOT NULL,
    examiner_name TEXT NOT NULL,
    PRIMARY KEY (order_history_id, examiner_name)
);

CREATE TABLE IF NOT EXISTS user_deposit_mapping (
    deposit_id uuid REFERENCES deposits(deposit_id) ON DELETE CASCADE NOT NULL,
    user_id uuid REFERENCES users(user_id) ON DELETE CASCADE NOT NULL,
    PRIMARY KEY (deposit_id, user_id)
);

CREATE VIEW clerks AS
    SELECT * FROM users WHERE role = 'clerk';

CREATE VIEW customers AS
    SELECT * FROM users WHERE role = 'customer';