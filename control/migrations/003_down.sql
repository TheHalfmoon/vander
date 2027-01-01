-- Offline only. Retain public audit and financial history. Never cascade.
DROP FUNCTION dispatch.prune();
DROP FUNCTION dispatch.authorized(text,text,oid,uuid);
DROP FUNCTION dispatch.take(uuid,text);
DROP FUNCTION dispatch.identity();
DROP TABLE dispatch.ticket, dispatch.binding;
DROP SCHEMA dispatch;
REVOKE USAGE ON SCHEMA public FROM vander_dispatch_owner;
REVOKE SELECT ON public.jobs, public.operations, public.boxes, public.tasks, public.credentials,
    public.budgets, public.profile FROM vander_dispatch_owner;
REVOKE UPDATE(state,lease,deadline) ON public.jobs FROM vander_dispatch_owner;
REVOKE INSERT ON public.audit, public.outbox FROM vander_dispatch_owner;
DROP ROLE vander_claimant, vander_dispatch_owner;
