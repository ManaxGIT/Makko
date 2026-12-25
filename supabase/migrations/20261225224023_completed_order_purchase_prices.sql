create table public.completed_order_purchase_prices (
  item_id uuid primary key references public.request_items(id) on delete cascade,
  actual_name text not null check (char_length(btrim(actual_name)) between 1 and 160),
  actual_quantity numeric(10,3) not null check (actual_quantity > 0),
  actual_unit text not null check (char_length(btrim(actual_unit)) between 1 and 30),
  package_description text check (char_length(package_description) <= 160),
  paid_amount numeric(12,2) not null check (paid_amount > 0),
  purchase_place text not null check (char_length(btrim(purchase_place)) between 1 and 160),
  review_flags text[] not null,
  updated_at timestamptz not null default now()
);

alter table public.completed_order_purchase_prices enable row level security;
revoke all on public.completed_order_purchase_prices from public, anon, authenticated;
grant select, insert, update on public.completed_order_purchase_prices to service_role;

create function public.completed_order_purchase_prices_for_shopper(
  target_request_id uuid, shopper_id uuid, submitted_prices jsonb default null
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare request_status public.request_status;
begin
  select r.status into request_status from public.shopping_requests r
    where r.id = target_request_id for update;
  if not found or not exists (
    select 1 from public.request_assignments a where a.request_id = target_request_id
      and a.shopper_id = completed_order_purchase_prices_for_shopper.shopper_id
      and a.released_at is null and a.status = 'completed'
  ) then
    return jsonb_build_object('error', 'purchase_prices_unavailable');
  end if;
  if request_status <> 'completed' then return jsonb_build_object('error', 'purchase_prices_unavailable'); end if;

  if submitted_prices is not null then
    if jsonb_typeof(submitted_prices) <> 'array' then return jsonb_build_object('error', 'invalid_purchase_prices'); end if;
    if jsonb_array_length(submitted_prices) not between 1 and 100 then return jsonb_build_object('error', 'invalid_purchase_prices'); end if;
    if exists (
      select 1 from jsonb_to_recordset(submitted_prices) as x(item_id uuid)
      left join public.request_items i on i.id = x.item_id and i.request_id = target_request_id
      where i.id is null
    ) or exists (
      select 1 from jsonb_to_recordset(submitted_prices) as x(item_id uuid)
      group by x.item_id having count(*) > 1
    ) then return jsonb_build_object('error', 'invalid_purchase_prices'); end if;

    insert into public.completed_order_purchase_prices (
      item_id, actual_name, actual_quantity, actual_unit, package_description, paid_amount, purchase_place, review_flags
    )
    select x.item_id, btrim(x.actual_name), x.actual_quantity, btrim(x.actual_unit),
      nullif(btrim(x.package_description), ''), x.paid_amount, btrim(x.purchase_place),
      array_remove(array[
        case when lower(btrim(x.actual_unit)) in ('hộp','gói','túi','khay','vỉ','chai','lon','bó','lốc','thùng','bịch')
          and nullif(btrim(x.package_description), '') is null then 'package_details_missing' end,
        case when lower(btrim(x.actual_name)) <> lower(btrim(i.name))
          or x.actual_quantity <> i.quantity or lower(btrim(x.actual_unit)) <> lower(btrim(i.unit))
          then 'purchase_differs_from_request' end
      ], null)
    from jsonb_to_recordset(submitted_prices) as x(
      item_id uuid, actual_name text, actual_quantity numeric, actual_unit text,
      package_description text, paid_amount numeric, purchase_place text
    )
    join public.request_items i on i.id = x.item_id and i.request_id = target_request_id
    on conflict (item_id) do update set
      actual_name = excluded.actual_name, actual_quantity = excluded.actual_quantity,
      actual_unit = excluded.actual_unit, package_description = excluded.package_description,
      paid_amount = excluded.paid_amount, purchase_place = excluded.purchase_place,
      review_flags = excluded.review_flags, updated_at = now();
  end if;

  return coalesce((
    select jsonb_agg(to_jsonb(p) - 'updated_at' order by i.sort_order)
    from public.completed_order_purchase_prices p join public.request_items i on p.item_id = i.id
    where i.request_id = target_request_id
  ), '[]'::jsonb);
end;
$$;

revoke all on function public.completed_order_purchase_prices_for_shopper(uuid,uuid,jsonb) from public, anon, authenticated;
grant execute on function public.completed_order_purchase_prices_for_shopper(uuid,uuid,jsonb) to service_role;
