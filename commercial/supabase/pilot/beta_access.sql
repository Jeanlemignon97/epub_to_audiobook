-- Only the isolated pilot runtime can use this directory. No Auth tokens,
-- provider metadata, credentials or profile contents are returned.
create function liseo_pilot.confirmed_readers()
returns table (id text, email text, joined bigint)
language sql stable security definer set search_path = ''
as $$
  select u.id::text, u.email::text, extract(epoch from u.created_at)::bigint
  from auth.users as u
  where u.email_confirmed_at is not null and u.email is not null
    and u.deleted_at is null and not u.is_anonymous
$$;
revoke all on function liseo_pilot.confirmed_readers() from public, anon, authenticated, service_role;
grant execute on function liseo_pilot.confirmed_readers() to liseo_pilot_api;

create table liseo_pilot.beta_access (
  user_id uuid primary key references auth.users(id) on delete cascade,
  status text not null check (status in ('pending','active','suspended')),
  requested bigint,
  valid_until bigint not null default 0,
  revision integer not null check (revision > 0)
);
alter table liseo_pilot.beta_access enable row level security;
revoke all on liseo_pilot.beta_access from public, anon, authenticated, service_role;
grant select,insert,update on liseo_pilot.beta_access to liseo_pilot_api;
create policy beta_access_runtime on liseo_pilot.beta_access
  for all to liseo_pilot_api using (true) with check (true);
