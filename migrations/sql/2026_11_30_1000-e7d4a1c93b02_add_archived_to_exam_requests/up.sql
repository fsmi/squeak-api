-- UPGRADE SQL for 2026_11_30_1000-e7d4a1c93b02_add_archived_to_exam_requests

ALTER TABLE exam_requests
	ADD COLUMN archived boolean DEFAULT false NOT NULL;
