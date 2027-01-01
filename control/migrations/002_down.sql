-- Fixture only. Disconnect and remove the dedicated project logins first.
SET LOCAL search_path = pg_catalog, public, pg_temp;
SELECT pg_advisory_xact_lock(80731429);
DO $$
BEGIN
    IF EXISTS (SELECT FROM public.project_login)
       OR EXISTS (SELECT FROM pg_auth_members
                  WHERE roleid IN ('vander_project_worker'::regrole, 'vander_project_reader'::regrole)) THEN
        RAISE EXCEPTION 'scope logins still active' USING ERRCODE = '55006';
    END IF;
END
$$;
DROP POLICY project_jobs ON public.jobs;
DROP POLICY project_credentials ON public.credentials;
DROP POLICY project_operations ON public.operations;
DROP POLICY project_boxes ON public.boxes;
DROP POLICY project_tasks ON public.tasks;
ALTER TABLE public.jobs DROP CONSTRAINT scope_job, DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.operations DROP CONSTRAINT scope_operation, DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.boxes DROP CONSTRAINT scope_lineage, DROP CONSTRAINT scope_box_task, DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.credentials DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.tasks DISABLE ROW LEVEL SECURITY;
DROP TABLE public.project_login;
REVOKE SELECT(id, box, actor, state, payload) ON public.jobs FROM vander_project_worker;
REVOKE SELECT(id, task) ON public.credentials FROM vander_project_worker;
REVOKE SELECT(id, box, action) ON public.operations FROM vander_project_reader, vander_project_worker;
REVOKE SELECT ON public.tasks, public.boxes FROM vander_project_reader, vander_project_worker;
REVOKE USAGE ON SCHEMA public FROM vander_project_reader, vander_project_worker;
DROP ROLE vander_project_reader, vander_project_worker;
