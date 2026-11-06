INSERT INTO faculties (name) VALUES ('Informatik'), ('Mathematik');
INSERT INTO accounting_positions VALUES ('534a0680-0ece-437c-a79a-85e95fb6d3e3', 'Info Kasse', ''::hstore), ('de242675-405f-46c1-8945-140c4ec6c3be', 'Mathe Kasse', ''::hstore);
INSERT INTO payment_methods (payment_method_id, name, is_default, can_payout, failure_prone, data) VALUES ('33c45dfb-a435-4c30-8dbd-d820fc4d0486', 'Bar', 'f', 't', 't', ''::hstore), ('cb44c47b-c2b5-47d4-b084-afd7dd8b6f6a', 'Karte', 'f', 'f','f', ''::hstore);
INSERT INTO accounting_position_payment_method VALUES ('534a0680-0ece-437c-a79a-85e95fb6d3e3', '33c45dfb-a435-4c30-8dbd-d820fc4d0486'), ('534a0680-0ece-437c-a79a-85e95fb6d3e3','cb44c47b-c2b5-47d4-b084-afd7dd8b6f6a'), ('de242675-405f-46c1-8945-140c4ec6c3be', '33c45dfb-a435-4c30-8dbd-d820fc4d0486'), ('de242675-405f-46c1-8945-140c4ec6c3be','cb44c47b-c2b5-47d4-b084-afd7dd8b6f6a');
INSERT INTO printers VALUES ('d8fcb1e2-a037-437c-9329-5cdcf3d6c37b', 'Drucker', ''::hstore);
INSERT INTO printer_accounting_position VALUES ('d8fcb1e2-a037-437c-9329-5cdcf3d6c37b', '534a0680-0ece-437c-a79a-85e95fb6d3e3'), ('d8fcb1e2-a037-437c-9329-5cdcf3d6c37b', 'de242675-405f-46c1-8945-140c4ec6c3be');
