create or replace function public.admin_get_order(target_order_id uuid,order_type text) returns jsonb
language plpgsql security definer set search_path='' as $$
declare result jsonb;begin
 perform private.require_makko_admin();
 select to_jsonb(o) into result from public.admin_order_rows o where o.id=target_order_id and o.type=order_type;
 if result is null then raise exception 'order_not_found';end if;
 if order_type='errand' then
  result:=result||jsonb_build_object('items',coalesce((select jsonb_agg(jsonb_build_object('name',name,'quantity',quantity,'unit',unit,'note',note) order by sort_order) from public.request_items where request_id=target_order_id),'[]'::jsonb),
   'history',coalesce((select jsonb_agg(jsonb_build_object('status',to_status,'created_at',created_at) order by created_at,id) from public.request_status_history where request_id=target_order_id),'[]'::jsonb));
 else
  result:=result||jsonb_build_object('menu',(select w.menu from public.weekly_food_weeks w join public.weekly_food_orders o on o.week_id=w.id where o.id=target_order_id),'items','[]'::jsonb,'history','[]'::jsonb);
 end if;
 if order_type='errand' then
  result:=result||jsonb_build_object('photos',coalesce((select jsonb_agg(to_jsonb(p) order by p.created_at,p.id) from (
   select id,kind::text,'purchase-evidence'::text bucket,storage_path,created_at from public.purchase_evidence where request_id=target_order_id
   union all
   select id,case when kind::text='receipt' then 'receipt' else 'reference' end,'purchase-evidence',storage_path,created_at from public.request_images where request_id=target_order_id
  ) p),'[]'::jsonb));
 else
  result:=result||jsonb_build_object('photos',coalesce((select jsonb_agg(jsonb_build_object('id',id,'kind','delivery','bucket','weekly-food-delivery','storage_path',storage_path,'created_at',created_at) order by created_at,id) from public.weekly_food_delivery_evidence where order_id=target_order_id),'[]'::jsonb));
 end if;
 return result;
end $$;


-- Admin overrides are serialized with acceptance, chat, evidence and status writes.
-- Cancellation retains assignments, messages and evidence. Physical private Storage
-- objects are retained on hard deletion; their order metadata is removed below.
create function public.admin_manage_order(target_order_id uuid,order_type text,action_name text,expected_status text,confirmation_id uuid) returns uuid
language plpgsql security definer set search_path='' as $$
declare caller uuid:=private.require_makko_admin(); current_status text; recipients uuid[];
begin
 perform 1 from public.admin_memberships where user_id=caller for share;
 if not found then raise exception 'admin_required' using errcode='42501'; end if;
 if confirmation_id is distinct from target_order_id or action_name not in ('cancel','delete') or action_name is null then raise exception 'invalid_confirmation'; end if;
 if order_type='errand' then
  select status::text into current_status from public.shopping_requests where id=target_order_id for update;
 elsif order_type='weekly' then
  select status into current_status from public.weekly_food_orders where id=target_order_id for update;
 else raise exception 'order_not_found'; end if;
 if current_status is null then raise exception 'order_not_found'; end if;
 if current_status is distinct from expected_status then raise exception 'invalid_transition'; end if;
 if action_name='cancel' then
  if current_status in ('completed','cancelled') then raise exception 'invalid_transition'; end if;
  if order_type='errand' then
   update public.shopping_requests set status='cancelled',cancelled_at=now() where id=target_order_id;
  else
   update public.weekly_food_orders set status='cancelled',cancelled_at=now() where id=target_order_id;
  end if;
 elsif order_type='weekly' then
  delete from public.weekly_food_delivery_evidence where order_id=target_order_id;
  delete from public.weekly_food_assignments where order_id=target_order_id;
  delete from public.weekly_food_orders where id=target_order_id;
 else
  select array_agg(distinct reviewee_id) into recipients from public.reviews where request_id=target_order_id;
  -- Same request -> profile lock order as submit_order_review; serialize aggregates.
  perform 1 from public.profiles where id=any(recipients) order by id for update;
  delete from public.reviews where request_id=target_order_id;
  update public.profiles p set average_rating=coalesce((select round(avg(rating),2) from public.reviews where reviewee_id=p.id),0),
   rating_count=(select count(*) from public.reviews where reviewee_id=p.id) where p.id=any(recipients);
  delete from public.messages where request_id=target_order_id;
  delete from public.receipts where request_id=target_order_id;
  delete from public.purchase_evidence where request_id=target_order_id;
  delete from public.request_status_history where request_id=target_order_id;
  delete from public.request_assignments where request_id=target_order_id;
  delete from public.shopping_requests where id=target_order_id;
 end if;
 return target_order_id;
end $$;
revoke all on function public.admin_get_order(uuid,text),public.admin_manage_order(uuid,text,text,text,uuid) from public,anon,authenticated,service_role;
grant execute on function public.admin_get_order(uuid,text),public.admin_manage_order(uuid,text,text,text,uuid) to authenticated;
