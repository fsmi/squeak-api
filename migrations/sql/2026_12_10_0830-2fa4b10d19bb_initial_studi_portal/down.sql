-- DOWNGRADE SQL for 2026_12_10_0830-2fa4b10d19bb_initial_studi_portal

DROP TABLE user_order_history_examiners;
DROP TABLE user_order_history_lectures;
DROP TABLE user_transactions_mapping;
DROP TABLE user_order_history;
DROP TABLE user_order_mapping;
DROP TABLE user_own_upload_mapping;
DROP TABLE user_deposit_mapping;

DROP VIEW clerks;
DROP VIEW customers;
ALTER TABLE users DROP COLUMN role;
DROP TYPE user_role;
ALTER TABLE users DROP COLUMN provider;

-- DROP old foreign key references
ALTER TABLE uploads DROP CONSTRAINT uploads_assigned_user_fkey;
ALTER TABLE exam_requests DROP CONSTRAINT exam_requests_assigned_user_fkey;
ALTER TABLE transactions DROP CONSTRAINT transactions_username_fkey;
ALTER TABLE print_jobs DROP CONSTRAINT print_jobs_username_fkey;
ALTER TABLE prepared_undo_transactions DROP CONSTRAINT prepared_undo_transactions_username_fkey;

ALTER TABLE users DROP CONSTRAINT users_pkey;
ALTER TABLE users DROP CONSTRAINT users_identifier_key;
ALTER TABLE users DROP COLUMN user_id;
ALTER TABLE users RENAME COLUMN identifier TO username;
ALTER TABLE users ADD CONSTRAINT users_pkey PRIMARY KEY (username);
ALTER TABLE users ALTER COLUMN display_name SET NOT NULL;

-- restore old foreign key references
ALTER TABLE uploads ADD CONSTRAINT uploads_assigned_user_fkey FOREIGN KEY (assigned_user) REFERENCES users(username);
ALTER TABLE exam_requests ADD CONSTRAINT exam_requests_assigned_user_fkey FOREIGN KEY (assigned_user) REFERENCES users(username);
ALTER TABLE transactions ADD CONSTRAINT transactions_username_fkey FOREIGN KEY (username) REFERENCES users(username);
ALTER TABLE print_jobs ADD CONSTRAINT print_jobs_username_fkey FOREIGN KEY (username) REFERENCES users(username);
ALTER TABLE prepared_undo_transactions ADD CONSTRAINT prepared_undo_transactions_username_fkey FOREIGN KEY (username) REFERENCES users(username);
