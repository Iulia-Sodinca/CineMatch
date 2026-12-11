-- Fresh public-release tables. Existing development tables are left untouched.
-- Run in Supabase SQL Editor. Only the trusted backend service role can access them.
begin;
create table if not exists public.cm_public_visitors (
 visitor_id text primary key check (visitor_id ~ '^[0-9a-f]{64}$'),
 created_at timestamptz not null default now(),
 app_rating smallint check (app_rating between 1 and 5)
);
create table if not exists public.cm_public_sessions (
 id uuid primary key,
 visitor_id text not null references public.cm_public_visitors(visitor_id),
 created_at timestamptz not null default now(),
 unique(id,visitor_id)
);
create table if not exists public.cm_public_requests (
 id uuid primary key,
 session_id uuid not null,
 visitor_id text not null,
 created_at timestamptz not null default now(),
 rating smallint check (rating between 1 and 5),
 foreign key(session_id,visitor_id) references public.cm_public_sessions(id,visitor_id)
);
create index if not exists cm_requests_visitor on public.cm_public_requests(visitor_id);
alter table public.cm_public_visitors enable row level security;
alter table public.cm_public_sessions enable row level security;
alter table public.cm_public_requests enable row level security;
revoke all on public.cm_public_visitors, public.cm_public_sessions, public.cm_public_requests from public, anon, authenticated;
grant select, insert, update on public.cm_public_visitors, public.cm_public_sessions, public.cm_public_requests to service_role;

create or replace function public.cm_register(p_visitor text,p_session uuid) returns void
language plpgsql security invoker set search_path='' as $$
begin
 insert into public.cm_public_visitors(visitor_id) values(p_visitor) on conflict do nothing;
 insert into public.cm_public_sessions(id,visitor_id) values(p_session,p_visitor) on conflict do nothing;
 if not exists(select 1 from public.cm_public_sessions where id=p_session and visitor_id=p_visitor) then raise exception 'Invalid session'; end if;
end; $$;

create or replace function public.cm_rate_app(p_visitor text,p_rating integer) returns void
language plpgsql security invoker set search_path='' as $$
begin
 if p_rating is null or p_rating not between 1 and 5 then raise exception 'Invalid rating'; end if;
 update public.cm_public_visitors set app_rating=p_rating where visitor_id=p_visitor and exists(select 1 from public.cm_public_requests where visitor_id=p_visitor);
 if not found then raise exception 'Try a recommendation before rating the app'; end if;
end; $$;

create or replace function public.cm_public_stats() returns jsonb
language sql stable security invoker set search_path='' as $$
 select jsonb_build_object(
 'visitors',(select count(*) from public.cm_public_visitors),
 'sessions',(select count(*) from public.cm_public_sessions),
 'requests',(select count(*) from public.cm_public_requests),
 'active_users',(select count(distinct visitor_id) from public.cm_public_requests),
 'app_ratings',(select count(app_rating) from public.cm_public_visitors),
 'app_average',(select avg(app_rating) from public.cm_public_visitors),
 'request_ratings',(select count(rating) from public.cm_public_requests),
 'request_average',(select avg(rating) from public.cm_public_requests),
 'request_raters',(select count(distinct visitor_id) from public.cm_public_requests where rating is not null),
 'app_distribution',coalesce((select jsonb_object_agg(stars,n) from (select app_rating stars,count(*) n from public.cm_public_visitors where app_rating is not null group by app_rating) a),'{}'::jsonb),
 'request_distribution',coalesce((select jsonb_object_agg(stars,n) from (select rating stars,count(*) n from public.cm_public_requests where rating is not null group by rating) a),'{}'::jsonb),
 'daily',coalesce((select jsonb_agg(to_jsonb(d) order by d.day) from (select (created_at at time zone 'UTC')::date day,count(*) requests,count(distinct visitor_id) active_users from public.cm_public_requests group by 1) d),'[]'::jsonb)
 ); $$;
revoke all on function public.cm_register(text,uuid),public.cm_rate_app(text,integer),public.cm_public_stats() from public,anon,authenticated;
grant execute on function public.cm_register(text,uuid),public.cm_rate_app(text,integer),public.cm_public_stats() to service_role;
commit;
