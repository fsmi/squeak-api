-- UPGRADE SQL for 2026_06_08_0853-78158fbe9d49_ip_based_default_accounting_position

CREATE TABLE IF NOT EXISTS accounting_positions_ip_mapping (
	ip_address inet PRIMARY KEY NOT NULL,
	accounting_position_id uuid REFERENCES accounting_positions(accounting_position_id)
);