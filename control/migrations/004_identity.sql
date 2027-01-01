-- Offline one-way hosted enrollment. The pinned issuer and cell scope are read-only.
CREATE SCHEMA vander_identity;
REVOKE ALL ON SCHEMA vander_identity FROM PUBLIC;
CREATE TABLE vander_identity.policy (
  id integer PRIMARY KEY CHECK(id=1),
  scope text NOT NULL UNIQUE, issuer text NOT NULL, audience text NOT NULL, root bytea NOT NULL
);
CREATE TABLE vander_identity.snapshot (
  id integer PRIMARY KEY CHECK(id=1), generation bigint NOT NULL CHECK(generation>=0)
);
INSERT INTO vander_identity.snapshot VALUES (1,0);
CREATE TABLE vander_identity.oidc_keys (
  id integer PRIMARY KEY CHECK(id=1), generation bigint NOT NULL, kid text NOT NULL,
  public bytea NOT NULL, issued bigint NOT NULL, expires bigint NOT NULL
);
CREATE TABLE vander_identity.directory (
  subject text NOT NULL, project text NOT NULL, member text NOT NULL,
  PRIMARY KEY(subject,project), UNIQUE(project,member),
  FOREIGN KEY(project,member) REFERENCES public.members(project,member)
);
CREATE TABLE vander_identity.disabled(subject text PRIMARY KEY);
CREATE TABLE vander_identity.challenges (
  nonce text PRIMARY KEY, subject text NOT NULL, project text NOT NULL, task text NOT NULL,
  issued bigint NOT NULL, FOREIGN KEY(subject,project)
  REFERENCES vander_identity.directory(subject,project) ON DELETE CASCADE
);
GRANT USAGE ON SCHEMA vander_identity TO vander_service;
GRANT SELECT ON ALL TABLES IN SCHEMA vander_identity TO vander_service;
GRANT UPDATE(generation) ON vander_identity.snapshot TO vander_service;
GRANT INSERT,UPDATE ON vander_identity.oidc_keys TO vander_service;
GRANT INSERT,DELETE ON vander_identity.challenges,vander_identity.directory TO vander_service;
GRANT INSERT ON vander_identity.disabled,public.bindings,public.members TO vander_service;
GRANT UPDATE(role) ON public.members TO vander_service;
UPDATE public.credentials SET revoked=1 WHERE revoked=0;
UPDATE public.members SET role='disabled';
