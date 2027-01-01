-- Dedicated expanded PG18 cell. Applied offline by pg_grants.install.
CREATE ROLE vander_test_funder NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE SCHEMA vander_prepaid;
REVOKE ALL ON SCHEMA vander_prepaid FROM PUBLIC;
CREATE TABLE vander_prepaid.funding (
    reference text PRIMARY KEY CHECK(reference ~ '^[a-z0-9_-]{1,96}$'),
    wallet text NOT NULL REFERENCES public.budgets(id) CHECK(wallet ~ '^wallet/[a-z0-9-]{1,48}$'),
    amount bigint NOT NULL CHECK(amount BETWEEN 1 AND 1000000000000),
    received timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX prepaid_wallet ON vander_prepaid.funding(wallet);
CREATE TABLE vander_prepaid.active_grants (
    box text PRIMARY KEY REFERENCES public.boxes(id),
    revision integer NOT NULL CHECK(revision>0),
    actor text NOT NULL REFERENCES public.credentials(id),
    issued bigint NOT NULL,
    deadline bigint NOT NULL CHECK(deadline>issued AND deadline-issued<=30)
);
GRANT USAGE ON SCHEMA vander_prepaid TO vander_service, vander_test_funder;
GRANT SELECT ON vander_prepaid.funding TO vander_service, vander_test_funder;
GRANT INSERT(reference,wallet,amount) ON vander_prepaid.funding TO vander_test_funder;
GRANT SELECT,INSERT,DELETE ON vander_prepaid.active_grants TO vander_service;

CREATE TABLE vander_prepaid.completions (
    id text PRIMARY KEY REFERENCES public.jobs(id), lease text NOT NULL,
    period text NOT NULL, cpu bigint NOT NULL, wall bigint NOT NULL,
    peak bigint NOT NULL, stored bigint NOT NULL, code integer NOT NULL, stopping boolean NOT NULL
);
GRANT INSERT,SELECT ON vander_prepaid.completions TO vander_service;

-- A shared cursor rotates the bounded retry page even across controller restarts.
CREATE TABLE vander_prepaid.sweep_cursor (
    slot integer PRIMARY KEY CHECK(slot=1), deadline bigint NOT NULL, job text NOT NULL
);
INSERT INTO vander_prepaid.sweep_cursor VALUES(1,0,'');
GRANT SELECT,UPDATE(deadline,job) ON vander_prepaid.sweep_cursor TO vander_service;
UPDATE public.profile SET backend='pg-prepaid-v2/linux-dev' WHERE id=1;
