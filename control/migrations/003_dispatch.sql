-- Dedicated PG18 database, offline transaction after 001. No grants to PUBLIC.
CREATE ROLE vander_claimant NOLOGIN;
CREATE ROLE vander_dispatch_owner NOLOGIN;
CREATE SCHEMA dispatch AUTHORIZATION vander_dispatch_owner;
GRANT USAGE ON SCHEMA public TO vander_dispatch_owner;
GRANT SELECT ON public.jobs, public.operations, public.boxes, public.tasks, public.credentials,
    public.budgets, public.profile TO vander_dispatch_owner;
GRANT UPDATE(state,lease,deadline) ON public.jobs TO vander_dispatch_owner;
GRANT INSERT ON public.audit, public.outbox TO vander_dispatch_owner;
SET LOCAL ROLE vander_dispatch_owner;
CREATE TABLE dispatch.binding (
    principal oid PRIMARY KEY,
    login name NOT NULL UNIQUE,
    project text NOT NULL,
    generation uuid NOT NULL DEFAULT gen_random_uuid(),
    seconds integer NOT NULL CHECK (seconds BETWEEN 1 AND 30),
    enabled boolean NOT NULL DEFAULT true
);
CREATE TABLE dispatch.ticket (
    operation text PRIMARY KEY,
    principal oid NOT NULL,
    generation uuid NOT NULL,
    project text NOT NULL,
    lease text NOT NULL UNIQUE,
    duration integer NOT NULL
);
CREATE FUNCTION dispatch.identity() RETURNS dispatch.binding
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT b.* FROM dispatch.binding b JOIN pg_roles r ON r.oid=b.principal AND r.rolname=b.login
    WHERE b.login=session_user AND b.enabled AND r.rolcanlogin
    AND NOT (r.rolsuper OR r.rolcreaterole OR r.rolbypassrls OR r.rolcreatedb)
    AND pg_has_role(r.oid,'vander_claimant','MEMBER')
    AND NOT pg_has_role(r.oid,'vander_service','MEMBER')
    FOR SHARE OF b
$$;
CREATE FUNCTION dispatch.take(expected uuid, wanted text DEFAULT NULL)
RETURNS TABLE(operation text, nonce text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE
    binding dispatch.binding;
    candidate record;
    ts bigint;
    duration integer;
    event_id text;
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'read committed required';
    END IF;
    PERFORM pg_advisory_xact_lock_shared(80731429);
    binding := dispatch.identity();
    IF binding.generation IS DISTINCT FROM expected OR expected IS NULL THEN
        RAISE insufficient_privilege;
    END IF;
    FOR candidate IN
        SELECT j.id,b.task FROM public.jobs j JOIN public.boxes b ON j.box=b.id
        JOIN public.tasks t ON t.id=b.task
        WHERE t.project=binding.project AND j.state='queued' AND (wanted IS NULL OR wanted=j.id)
        ORDER BY j.deadline,j.id
    LOOP
        CONTINUE WHEN NOT pg_try_advisory_xact_lock(301,hashtext(candidate.task));
        ts := floor(extract(epoch FROM clock_timestamp()));
        SELECT least(binding.seconds,(j.payload::jsonb->>'timeout_s')::int,b.expires-ts-1)
        INTO duration FROM public.jobs j
        JOIN public.operations o ON o.id=j.id AND o.box=j.box AND o.action='commands'
        JOIN public.boxes b ON b.id=j.box AND b.task=candidate.task
        JOIN public.tasks t ON t.id=b.task AND t.project=binding.project
        JOIN public.credentials c ON c.id=j.actor AND c.task=b.task
        JOIN public.budgets h ON h.id='box/'||b.id AND h.held>0
        WHERE j.id=candidate.id AND j.state='queued' AND j.deadline>ts
          AND j.payload IS NOT NULL AND j.lease IS NULL AND b.state='READY'
          AND c.revoked=0 AND c.expires>ts
          AND string_to_array(c.scopes,' ') @> ARRAY['files','run']
          AND b.hold_day=to_char(to_timestamp(ts) AT TIME ZONE 'UTC','YYYY-MM-DD')
          AND ts/86400=(ts+binding.seconds+2)/86400
          AND EXISTS (SELECT FROM public.profile WHERE id=1 AND backend='linux-dev')
        FOR UPDATE OF j;
        CONTINUE WHEN duration IS NULL OR duration<1;
        operation := candidate.id;
        nonce := replace(gen_random_uuid()::text,'-','');
        UPDATE public.jobs SET state='running',lease=nonce,deadline=ts+duration+3 WHERE id=operation;
        INSERT INTO dispatch.ticket VALUES(operation,binding.principal,expected,binding.project,nonce,duration);
        event_id := replace(gen_random_uuid()::text,'-','');
        INSERT INTO public.audit VALUES(event_id,ts,'claim/'||binding.login,'claim',operation);
        INSERT INTO public.outbox(event) VALUES(event_id);
        RETURN NEXT;
        RETURN;
    END LOOP;
END
$$;
CREATE FUNCTION dispatch.authorized(job text, token text, worker oid, epoch uuid) RETURNS integer
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT k.duration FROM dispatch.ticket k JOIN dispatch.binding b
        ON b.principal=k.principal AND b.generation=k.generation AND k.project=b.project
    JOIN pg_roles r ON r.oid=b.principal AND r.rolname=b.login
    JOIN public.jobs j ON j.id=k.operation AND j.lease=k.lease
    JOIN public.boxes x ON x.id=j.box JOIN public.tasks t ON t.id=x.task AND t.project=b.project
    JOIN public.credentials c ON c.id=j.actor AND c.task=x.task
    WHERE k.operation=job AND k.lease=token AND k.principal=worker AND k.generation=epoch
      AND b.enabled AND r.rolcanlogin AND pg_has_role(r.oid,'vander_claimant','MEMBER')
      AND NOT (r.rolsuper OR r.rolcreaterole OR r.rolbypassrls OR r.rolcreatedb)
      AND NOT pg_has_role(r.oid,'vander_service','MEMBER')
      AND c.revoked=0 AND least(j.deadline,c.expires,x.expires)>extract(epoch FROM clock_timestamp())
    FOR SHARE OF b
$$;
CREATE FUNCTION dispatch.prune() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    DELETE FROM dispatch.ticket WHERE operation IN (
        SELECT k.operation FROM dispatch.ticket k JOIN public.jobs j ON j.id=k.operation
        WHERE j.state IN ('failed','succeeded') ORDER BY k.operation LIMIT 128
    )
$$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA dispatch FROM PUBLIC;
GRANT USAGE ON SCHEMA dispatch TO vander_claimant,vander_service;
GRANT EXECUTE ON FUNCTION dispatch.identity(),dispatch.take(uuid,text) TO vander_claimant;
GRANT EXECUTE ON FUNCTION dispatch.prune() TO vander_service;
GRANT EXECUTE ON FUNCTION dispatch.authorized(text,text,oid,uuid) TO vander_service;
RESET ROLE;
