-- Synthetic profiles and orders, rolled back after verification.
begin;
do $$
declare
  buyer uuid := gen_random_uuid();
  shopper uuid := gen_random_uuid();
  candidate uuid;
  fixture record;
  test_order uuid;
  order_ids uuid[] := '{}';
  accepted_id uuid;
  quota jsonb;
  refusal text;
  i integer;
begin
  insert into auth.users(id) values (buyer), (shopper);
  for i in 1..3 loop
    insert into public.shopping_requests(customer_id,title,status,estimated_items_total,delivery_fee,
      delivery_recipient_name,delivery_phone,delivery_line1,delivery_city)
    values (buyer,'Quota fixture','open',100000,20000,'Test','0900000000','Test','Test')
    returning id into test_order;
    order_ids := array_append(order_ids, test_order);
  end loop;

  execute 'set local role authenticated';
  perform set_config('request.jwt.claim.sub', shopper::text, true);
  quota := public.get_order_acceptance_quota();
  if (quota->>'remaining')::integer <> 2 then raise exception 'new shopper quota: %', quota; end if;
  accepted_id := (public.accept_request(order_ids[1])).id;
  perform public.accept_request(order_ids[2]);
  if (public.accept_request(order_ids[1])).id <> accepted_id then
    raise exception 'retry did not return original assignment';
  end if;
  perform public.release_accepted_request(order_ids[1]);
  begin
    perform public.accept_request(order_ids[3]);
    raise exception 'over-quota acceptance succeeded';
  exception when raise_exception then
    if sqlerrm <> 'order_acceptance_limit_reached' then raise; end if;
    get stacked diagnostics refusal = pg_exception_detail;
    if (refusal::jsonb->>'used')::integer <> 2 then raise exception 'incorrect refusal: %', refusal; end if;
  end;
  execute 'reset role';
  if (select status from public.shopping_requests where id = order_ids[3]) <> 'open'
     or exists (select 1 from public.request_assignments where request_id = order_ids[3]) then
    raise exception 'quota refusal changed the order';
  end if;

  for fixture in select * from (values
    (12, 4, 4, 2), (12, 5, 6, 4), (34, 15, 20, 2), (34, 17, 20, 6)
  ) cases(completed, good, reviewed, daily_limit)
  loop
    candidate := gen_random_uuid();
    insert into auth.users(id) values (candidate);
    for i in 1..fixture.completed loop
      insert into public.shopping_requests(customer_id,title,status,estimated_items_total,delivery_fee,
        delivery_recipient_name,delivery_phone,delivery_line1,delivery_city,completed_at)
      values (buyer,'Quota history','completed',100000,20000,'Test','0900000000','Test','Test',now())
      returning id into test_order;
      insert into public.request_assignments(request_id,shopper_id,status,completed_at)
      values (test_order,candidate,'completed',now());
      if i <= fixture.reviewed then
        insert into public.reviews(request_id,reviewer_id,reviewee_id,rating)
        values (test_order,buyer,candidate,case when i <= fixture.good then 4 else 3 end);
      end if;
      -- Ratings received as a customer must not contribute to this quota.
      if i = 1 then
        insert into public.shopping_requests(customer_id,title,status,estimated_items_total,delivery_fee,
          delivery_recipient_name,delivery_phone,delivery_line1,delivery_city,completed_at)
        values (candidate,'Quota customer history','completed',100000,20000,'Test','0900000000','Test','Test',now())
        returning id into test_order;
        insert into public.request_assignments(request_id,shopper_id,status,completed_at)
        values (test_order,buyer,'completed',now());
        insert into public.reviews(request_id,reviewer_id,reviewee_id,rating)
        values (test_order,buyer,candidate,5);
      end if;
    end loop;
    insert into private.daily_order_acceptance_usage(shopper_id,local_day,used)
    values (candidate,(clock_timestamp() at time zone 'Asia/Ho_Chi_Minh')::date,2);
    execute 'set local role authenticated';
    perform set_config('request.jwt.claim.sub', candidate::text, true);
    quota := public.get_order_acceptance_quota();
    if (quota->>'daily_limit')::integer <> fixture.daily_limit
      or (quota->>'completed_orders')::integer <> fixture.completed
      or (quota->>'good_reviews')::integer <> fixture.good
      or (quota->>'customer_reviews')::integer <> fixture.reviewed
      or (quota->>'remaining')::integer <> fixture.daily_limit - 2 then
      raise exception 'quota tier mismatch: expected %, got %', fixture.daily_limit, quota;
    end if;
    execute 'reset role';
  end loop;

  insert into private.daily_order_acceptance_usage(shopper_id,local_day,used)
  values (shopper,'2000-01-01',2);
  quota := private.order_acceptance_quota(shopper, '2000-01-01 16:59:59+00');
  if (quota->>'remaining')::integer <> 0
    or (quota->>'resets_at')::timestamptz <> '2000-01-01 17:00:00+00'::timestamptz then
    raise exception 'incorrect quota before midnight: %', quota;
  end if;
  quota := private.order_acceptance_quota(shopper, '2000-01-01 17:00:00+00');
  if (quota->>'remaining')::integer <> 2 then raise exception 'incorrect quota after midnight: %', quota; end if;
end $$;
rollback;
