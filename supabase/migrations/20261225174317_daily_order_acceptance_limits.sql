create table private.daily_order_acceptance_usage (
  shopper_id uuid not null references public.profiles (id) on delete cascade,
  local_day date not null,
  used integer not null check (used >= 0),
  primary key (shopper_id, local_day)
);
alter table private.daily_order_acceptance_usage enable row level security;
revoke all on private.daily_order_acceptance_usage from public, anon, authenticated, service_role;

create function private.order_acceptance_quota(shopper uuid, at_time timestamptz)
returns jsonb language sql stable set search_path = '' as $$
  with history as (
    select count(*) as completed_orders,
           count(r.id) as customer_reviews,
           count(r.id) filter (where r.rating >= 4) as good_reviews
    from public.request_assignments a
    join public.shopping_requests o on o.id = a.request_id and o.status = 'completed'
    left join public.reviews r
      on r.request_id = o.id and r.reviewer_id = o.customer_id and r.reviewee_id = a.shopper_id
    where a.shopper_id = shopper and a.status = 'completed' and a.released_at is null
  ), tiers(daily_limit, completed_orders, good_reviews, good_review_percent) as (
    values (2, 0, 0, 0), (4, 10, 5, 80), (6, 30, 15, 80)
  ), eligible as (
    select max(t.daily_limit) as daily_limit from history h cross join tiers t
    where h.completed_orders >= t.completed_orders and h.good_reviews >= t.good_reviews
      and h.good_reviews * 100 >= h.customer_reviews * t.good_review_percent
  ), local_date as (
    select (at_time at time zone 'Asia/Ho_Chi_Minh')::date as day
  )
  select jsonb_build_object(
    'daily_limit', e.daily_limit, 'used', coalesce(u.used, 0),
    'remaining', greatest(e.daily_limit - coalesce(u.used, 0), 0),
    'resets_at', (d.day + 1)::timestamp at time zone 'Asia/Ho_Chi_Minh',
    'completed_orders', h.completed_orders, 'customer_reviews', h.customer_reviews,
    'good_reviews', h.good_reviews,
    'next_tier', (select to_jsonb(t) from tiers t where t.daily_limit > e.daily_limit order by t.daily_limit limit 1)
  )
  from history h cross join eligible e cross join local_date d
  left join private.daily_order_acceptance_usage u on u.shopper_id = shopper and u.local_day = d.day;
$$;
revoke all on function private.order_acceptance_quota(uuid, timestamptz) from public, anon, authenticated, service_role;

create function private.get_order_acceptance_quota()
returns jsonb language plpgsql security definer set search_path = '' as $$
declare shopper uuid := auth.uid();
begin
  if shopper is null then
    raise exception 'authentication_required' using errcode = '42501';
  end if;
  return private.order_acceptance_quota(shopper, statement_timestamp());
end;
$$;
revoke all on function private.get_order_acceptance_quota() from public, anon, authenticated, service_role;
grant execute on function private.get_order_acceptance_quota() to authenticated;

create function public.get_order_acceptance_quota()
returns jsonb language sql security invoker set search_path = '' as $$
  select private.get_order_acceptance_quota();
$$;
revoke all on function public.get_order_acceptance_quota() from public, anon, authenticated, service_role;
grant execute on function public.get_order_acceptance_quota() to authenticated;

create function private.reserve_order_acceptance()
returns trigger language plpgsql set search_path = '' as $$
declare
  accepted_time timestamptz;
  acceptance_day date;
  quota jsonb;
begin
  -- The acceptance RPC already holds the order lock. Serialize this shopper across
  -- orders and midnight using the same order -> profile lock order as reviews.
  perform 1 from public.profiles where id = new.shopper_id for no key update;
  accepted_time := clock_timestamp();
  acceptance_day := (accepted_time at time zone 'Asia/Ho_Chi_Minh')::date;
  quota := private.order_acceptance_quota(new.shopper_id, accepted_time);
  if (quota->>'remaining')::integer = 0 then
    raise exception 'order_acceptance_limit_reached' using detail = quota::text;
  end if;

  insert into private.daily_order_acceptance_usage as u (shopper_id, local_day, used)
  values (new.shopper_id, acceptance_day, 1)
  on conflict (shopper_id, local_day) do update set used = u.used + 1;
  new.accepted_at := accepted_time;
  return new;
end;
$$;
revoke all on function private.reserve_order_acceptance() from public, anon, authenticated, service_role;

-- Install the trigger before taking the backfill snapshot. The assignment-table
-- lock from CREATE TRIGGER serializes activation with older acceptance calls.
create trigger reserve_order_acceptance
before insert on public.request_assignments
for each row when (new.status = 'active' and new.released_at is null)
execute function private.reserve_order_acceptance();

with activation_day as (
  select (clock_timestamp() at time zone 'Asia/Ho_Chi_Minh')::date as day
)
insert into private.daily_order_acceptance_usage (shopper_id, local_day, used)
select a.shopper_id, d.day, count(*)::integer
from public.request_assignments a cross join activation_day d
where a.accepted_at >= d.day::timestamp at time zone 'Asia/Ho_Chi_Minh'
  and a.accepted_at < (d.day + 1)::timestamp at time zone 'Asia/Ho_Chi_Minh'
group by a.shopper_id, d.day;

-- Keep the RPC response contract. A retry of a still-accepted assignment
-- returns the earlier assignment without inserting or spending another turn.
create or replace function public.accept_request(target_request_id uuid)
returns public.request_assignments
language plpgsql security definer set search_path = '' as $$
declare
  shopper uuid := auth.uid();
  target public.shopping_requests;
  accepted_assignment public.request_assignments;
begin
  if shopper is null then
    raise exception 'authentication_required' using errcode = '42501';
  end if;

  select * into target from public.shopping_requests where id = target_request_id for update;
  if target.status = 'accepted' then
    select * into accepted_assignment from public.request_assignments
    where request_id = target.id and shopper_id = shopper and status = 'active' and released_at is null;
    if found then
      return accepted_assignment;
    end if;
  end if;
  if target.id is null or target.status <> 'open' or target.customer_id = shopper then
    raise exception 'request_not_available' using errcode = 'P0001';
  end if;

  update public.shopping_requests set status = 'accepted' where id = target.id;
  insert into public.request_assignments (request_id, shopper_id)
  values (target.id, shopper) returning * into accepted_assignment;
  return accepted_assignment;
end;
$$;
