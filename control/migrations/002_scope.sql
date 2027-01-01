-- Optional reversible fixture profile after 001. Execute offline in one transaction
-- as the cluster administrator, with application admission and workers offline.
SET LOCAL search_path = pg_catalog, public, pg_temp;
SELECT pg_advisory_xact_lock(80731429);
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_class WHERE relnamespace = 'public'::regnamespace
        AND relname IN ('tasks','boxes','jobs','credentials','operations')
        AND (relrowsecurity OR relforcerowsecurity)) THEN
        RAISE EXCEPTION 'existing policy boundary' USING ERRCODE = '55000';
    END IF;
END
$$;
-- Retain the credential projection until rollback eligibility closes.

CREATE ROLE vander_project_reader NOLOGIN;
CREATE ROLE vander_project_worker NOLOGIN;
CREATE TABLE public.project_login (
    principal name PRIMARY KEY,
    project text NOT NULL REFERENCES public.project_org_v1(project)
);
ALTER TABLE public.project_login ENABLE ROW LEVEL SECURITY;
CREATE POLICY self_only ON public.project_login FOR SELECT
    TO vander_project_reader, vander_project_worker USING (principal = session_user);

-- Reject inconsistent lineage even when populated by the fixture administrator.
ALTER TABLE public.boxes ADD CONSTRAINT scope_box_task UNIQUE (id, task),
    ADD CONSTRAINT scope_lineage FOREIGN KEY (parent, task) REFERENCES public.boxes(id, task);
ALTER TABLE public.operations ADD CONSTRAINT scope_operation UNIQUE (id, box);
ALTER TABLE public.jobs ADD CONSTRAINT scope_job FOREIGN KEY (id, box) REFERENCES public.operations(id, box);

ALTER TABLE public.tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.boxes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.operations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.jobs ENABLE ROW LEVEL SECURITY;
CREATE POLICY project_tasks ON public.tasks FOR SELECT
    TO vander_project_reader, vander_project_worker
    USING (project IN (SELECT project FROM public.project_login));
CREATE POLICY project_boxes ON public.boxes FOR SELECT
    TO vander_project_reader, vander_project_worker
    USING (task IN (SELECT id FROM public.tasks));
CREATE POLICY project_operations ON public.operations FOR SELECT
    TO vander_project_reader, vander_project_worker
    USING (box IN (SELECT id FROM public.boxes));
CREATE POLICY project_credentials ON public.credentials FOR SELECT
    TO vander_project_worker USING (task IN (SELECT id FROM public.tasks));
CREATE POLICY project_jobs ON public.jobs FOR SELECT
    TO vander_project_worker USING (EXISTS (
        SELECT 1 FROM public.boxes b JOIN public.credentials c ON c.task=b.task
        WHERE b.id=jobs.box AND c.id=jobs.actor
    ));

GRANT USAGE ON SCHEMA public TO vander_project_reader, vander_project_worker;
GRANT SELECT(project) ON public.project_login TO vander_project_reader, vander_project_worker;
GRANT SELECT ON public.tasks, public.boxes TO vander_project_reader, vander_project_worker;
GRANT SELECT(id, box, action) ON public.operations TO vander_project_reader, vander_project_worker;
GRANT SELECT(id, task) ON public.credentials TO vander_project_worker;
GRANT SELECT(id, box, actor, state, payload) ON public.jobs TO vander_project_worker;
