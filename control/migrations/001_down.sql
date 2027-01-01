-- This projection never accepts authoritative writes.
DROP TABLE public.tenant_cutover_v1;
DROP TRIGGER project_owner_v1 ON public.tasks;
DROP FUNCTION public.bind_project_v1();
ALTER TABLE public.tasks DROP CONSTRAINT task_owner_v1;
DROP TABLE public.project_org_v1;
