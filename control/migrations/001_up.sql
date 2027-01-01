-- Only the trusted migration role owns tasks. No write grants on project_org_v1.
CREATE TABLE public.project_org_v1 (
    project text PRIMARY KEY,
    org text NOT NULL,
    UNIQUE (project, org)
);
INSERT INTO public.project_org_v1
    SELECT project, org FROM public.tasks
    UNION
    SELECT split_part(resource,'/',2), split_part(resource,'/',1) FROM public.audit
    WHERE actor='owner' AND action='project-parent';
ALTER TABLE public.tasks ADD CONSTRAINT task_owner_v1
    FOREIGN KEY (project, org) REFERENCES public.project_org_v1(project, org)
    DEFERRABLE INITIALLY DEFERRED;

-- Preserve positional V3 inserts. Uniqueness serializes competing first writers.
CREATE FUNCTION public.bind_project_v1() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.audit WHERE actor='owner' AND action='project-parent'
               AND split_part(resource,'/',2)=NEW.project AND split_part(resource,'/',1)<>NEW.org) THEN
        RAISE EXCEPTION 'conflicting catalog ownership' USING ERRCODE='23503';
    END IF;
    INSERT INTO public.project_org_v1 VALUES (NEW.project, NEW.org)
        ON CONFLICT (project) DO NOTHING;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION public.bind_project_v1() FROM PUBLIC;
CREATE TRIGGER project_owner_v1 AFTER INSERT ON public.tasks
    FOR EACH ROW EXECUTE FUNCTION public.bind_project_v1();

-- Historical cutover evidence only. Live authorization always reads credentials.
CREATE TABLE public.tenant_cutover_v1 (
    credential text PRIMARY KEY,
    task text NOT NULL,
    project text NOT NULL,
    org text NOT NULL,
    scopes text NOT NULL,
    revoked integer NOT NULL CHECK (revoked IN (0,1)),
    expires bigint NOT NULL
);
INSERT INTO public.tenant_cutover_v1
SELECT c.id, c.task, t.project, t.org, c.scopes, c.revoked, c.expires
FROM public.credentials c LEFT JOIN public.tasks t ON t.id = c.task;
GRANT SELECT ON public.tenant_cutover_v1 TO vander_service;
