-- Run once as the bootstrap owner; runtime roles must not own these tables.
CREATE SCHEMA online;
REVOKE ALL ON SCHEMA online FROM PUBLIC, text2sql_query;
CREATE TABLE online.usage(day date NOT NULL, key text NOT NULL, used integer NOT NULL CHECK(used>0), PRIMARY KEY(day,key));
CREATE TABLE online.slot(singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), owner uuid);
INSERT INTO online.slot(singleton) VALUES(true);
CREATE TABLE online.tokens(hash text PRIMARY KEY, used_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP);
REVOKE ALL ON ALL TABLES IN SCHEMA online FROM PUBLIC, text2sql_query;
GRANT USAGE ON SCHEMA online TO text2sql_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA online TO text2sql_app;
