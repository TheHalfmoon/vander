-- Apply once after schema bootstrap, in a dedicated cluster as the schema owner.
BEGIN;
CREATE ROLE vander_service NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE vander_reports NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO vander_service, vander_reports;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO vander_service;
GRANT SELECT ON credits,statements,movements,postings,profile,settings,journal,samples,budgets,audit TO vander_reports;
GRANT INSERT ON movements,tasks,credentials,budgets,boxes,files,journal,operations,requests,audit,outbox,jobs,samples TO vander_service;
GRANT UPDATE(revoked) ON credentials TO vander_service;
GRANT UPDATE(held,spent) ON budgets TO vander_service;
GRANT UPDATE(state,revision,touched,hold_day) ON boxes TO vander_service;
GRANT UPDATE(content),DELETE ON files TO vander_service;
GRANT UPDATE(frames) ON operations TO vander_service;
GRANT UPDATE(state,lease,deadline,payload,reason) ON jobs TO vander_service;
GRANT INSERT,UPDATE,DELETE ON sleepers TO vander_service;
COMMIT;
