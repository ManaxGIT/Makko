-- Synthetic fixtures only; every change, including ratings, is rolled back.
begin;
select set_config('request.jwt.claim.sub',(select a.user_id::text from public.admin_memberships a join public.profiles p on p.id=a.user_id where p.account_status='active' limit 1),true);
select set_config('test.admin',auth.uid()::text,true);
select set_config('test.shopper',(select id::text from public.profiles where account_status='active' and id<>auth.uid() and not exists(select 1 from public.admin_memberships where user_id=profiles.id) limit 1),true);
do $$ declare r uuid; a uuid; w uuid; st text; response jsonb; shopper uuid:=current_setting('test.shopper')::uuid;begin
 if auth.uid() is null or shopper is null then raise exception 'fixtures_require_two_active_accounts'; end if;
 foreach st in array array['draft','open','accepted','shopping','delivering','delivered','completed','cancelled','disputed'] loop
  insert into public.shopping_requests(customer_id,title,status,estimated_items_total,delivery_recipient_name,delivery_phone,delivery_line1,delivery_city,completed_at,cancelled_at)
   values(auth.uid(),'Rollback admin order',st::public.request_status,100000,'Fixture','0900000000','Fixture','Đà Nẵng',case when st='completed' then now() end,case when st='cancelled' then now() end) returning id into r;
  insert into public.request_assignments(request_id,shopper_id) values(r,shopper) returning id into a;
  insert into public.messages(request_id,sender_id,body) values(r,auth.uid(),'Retained history fixture');
  insert into public.purchase_evidence(request_id,uploaded_by,kind,storage_path) values(r,shopper,'goods','rollback/'||r::text||'/goods.jpg');
  insert into public.request_items(request_id,name,quantity,unit) values(r,'Fixture',1,'kg');
  response:=public.admin_get_order(r,'errand');
  if jsonb_array_length(response->'photos')<>1 then raise exception 'photo_metadata_missing'; end if;
  begin
   perform public.admin_manage_order(r,'errand','delete',st,gen_random_uuid());raise exception 'bad_confirmation_allowed';
  exception when raise_exception then if sqlerrm<>'invalid_confirmation' then raise; end if; end;
  begin
   perform public.admin_manage_order(r,'errand','delete','nonexistent',r);raise exception 'stale_status_allowed';
  exception when raise_exception then if sqlerrm<>'invalid_transition' then raise; end if; end;
  perform set_config('request.jwt.claim.sub',shopper::text,true);
  begin
   perform public.admin_manage_order(r,'errand','delete',st,r);raise exception 'outsider_allowed';
  exception when insufficient_privilege then null; end;
  perform set_config('request.jwt.claim.sub',current_setting('test.admin'),true);
  if st not in ('completed','cancelled') then
   perform public.admin_manage_order(r,'errand','cancel',st,r);
   if (select status from public.shopping_requests where id=r)<>'cancelled'
    or not exists(select 1 from public.messages where request_id=r)
    or not exists(select 1 from public.request_assignments where id=a and released_at is null)
    or not exists(select 1 from public.purchase_evidence where request_id=r)
    or not exists(select 1 from public.request_status_history where request_id=r and to_status='cancelled' and actor_id=auth.uid()) then raise exception 'cancel_lost_history'; end if;
   st:='cancelled';
  end if;
  if st='completed' then
   insert into public.reviews(request_id,reviewer_id,reviewee_id,rating) values(r,auth.uid(),shopper,5);
   update public.profiles set rating_count=(select count(*) from public.reviews where reviewee_id=shopper),average_rating=(select avg(rating) from public.reviews where reviewee_id=shopper) where id=shopper;
  end if;
  perform public.admin_manage_order(r,'errand','delete',st,r);
  if exists(select 1 from public.shopping_requests where id=r) or exists(select 1 from public.messages where request_id=r) or exists(select 1 from public.reviews where request_id=r) then raise exception 'delete_incomplete'; end if;
  if (select rating_count from public.profiles where id=shopper)<>(select count(*) from public.reviews where reviewee_id=shopper) then raise exception 'rating_count_incorrect'; end if;
 end loop;
 insert into public.weekly_food_weeks(week_start,delivery_deadline,menu,created_by) values('2099-02-02','2099-02-01 23:59:59.999999+07','[{"name":"Fixture","quantity":"1 kg"}]',auth.uid()) returning id into w;
 foreach st in array array['registered','accepted','delivering','delivered','completed','cancelled'] loop
  insert into public.weekly_food_orders(customer_id,week_id,submission_key,people,meals,price,status,delivery_deadline,recipient_name,recipient_phone,delivery_address,shopper_id,accepted_at,handover_at,delivered_at,completed_at,cancelled_at)
  values(auth.uid(),w,gen_random_uuid(),1,'dinner',249000,st,'2099-02-01','Fixture','0900000000','Fixture',shopper,now(),case when st in ('delivering','delivered','completed') then now() end,case when st in ('delivered','completed') then now() end,case when st='completed' then now() end,case when st='cancelled' then now() end) returning id into r;
  insert into public.weekly_food_assignments(order_id,shopper_id) values(r,shopper);
  insert into public.weekly_food_delivery_evidence(order_id,uploaded_by,storage_path) values(r,shopper,'rollback/'||r::text);
  if jsonb_array_length(public.admin_get_order(r,'weekly')->'photos')<>1 then raise exception 'weekly_photos_missing'; end if;
  if st not in ('completed','cancelled') then
   perform public.admin_manage_order(r,'weekly','cancel',st,r);st:='cancelled';
   if not exists(select 1 from public.weekly_food_assignments where order_id=r) or not exists(select 1 from public.weekly_food_delivery_evidence where order_id=r) then raise exception 'weekly_cancel_lost_history'; end if;
  end if;
  perform public.admin_manage_order(r,'weekly','delete',st,r);
  if exists(select 1 from public.weekly_food_orders where id=r) or exists(select 1 from public.weekly_food_assignments where order_id=r) or exists(select 1 from public.weekly_food_delivery_evidence where order_id=r) then raise exception 'weekly_delete_incomplete'; end if;
 end loop;
 if not exists(select 1 from public.weekly_food_weeks where id=w) then raise exception 'catalogue_removed'; end if;
end $$;
rollback;
