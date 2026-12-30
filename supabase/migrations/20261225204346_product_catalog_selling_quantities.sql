-- Price normalization is independent of the embedding and refreshes by listing snapshot.
create table public.product_catalog_selling_quantities (
  record_key text primary key references public.product_catalog (record_key) on delete cascade,
  source_price_vnd numeric(12,2) not null check (source_price_vnd > 0),
  source_collected_at timestamptz,
  selling_unit text,
  quantity_per_selling_unit numeric,
  quantity_unit text,
  status text not null check (status in ('ready', 'missing', 'ambiguous', 'conflict')),
  review_reason text,
  constraint selling_quantity_evidence check (
    (status = 'ready' and selling_unit is not null
      and quantity_per_selling_unit is not null and quantity_per_selling_unit > 0
      and quantity_unit is not null and review_reason is null)
    or (status <> 'ready' and quantity_per_selling_unit is null
      and quantity_unit is null and review_reason is not null)
  )
);

alter table public.product_catalog_selling_quantities enable row level security;
revoke all on table public.product_catalog_selling_quantities from public, anon, authenticated;
grant select, insert, update on table public.product_catalog_selling_quantities to service_role;

-- Keep the original ranker and its vector index settings.
create or replace function public.search_product_catalog_with_quantities(
  p_query_embedding extensions.vector(1024),
  p_name_search text,
  p_embedding_model text,
  p_limit_per_source integer default 5
)
returns table (
  source text,
  sku text,
  name text,
  brand text,
  category_names jsonb,
  unit text,
  selling_unit text,
  package_size_raw text,
  price_vnd numeric,
  price_basis text,
  price_scope text,
  collected_at timestamptz,
  image_url text,
  product_url text,
  quantity_status text,
  measure_role_status text,
  review_flags jsonb,
  vector_similarity double precision,
  search_score double precision,
  selling_quantity jsonb
)
language sql stable security invoker
set search_path = ''
as $$
  select r.source, r.sku, r.name, r.brand, r.category_names, r.unit, r.selling_unit,
    r.package_size_raw, r.price_vnd, r.price_basis, r.price_scope, r.collected_at,
    r.image_url, r.product_url, r.quantity_status, r.measure_role_status,
    r.review_flags, r.vector_similarity, r.search_score,
    case when q.match_count = 1 then q.normalized end
  from public.search_product_catalog(
    p_query_embedding, p_name_search, p_embedding_model, p_limit_per_source
  ) with ordinality as r
  cross join lateral (
    select count(*) as match_count,
      jsonb_agg(case when n.record_key is not null then jsonb_build_object(
        'status', n.status,
        'review_reason', n.review_reason,
        'selling_unit', n.selling_unit,
        'quantity_per_selling_unit', n.quantity_per_selling_unit,
        'quantity_unit', n.quantity_unit
      ) end) -> 0 as normalized
    from public.product_catalog p
    left join public.product_catalog_selling_quantities n on n.record_key = p.record_key
      and n.source_price_vnd = p.price_vnd
      and n.source_collected_at is not distinct from p.collected_at
    where p.source = r.source and p.sku = r.sku and p.name = r.name
      and p.embedding_model = p_embedding_model and p.price_vnd = r.price_vnd
      and p.collected_at is not distinct from r.collected_at
      and p.product_url is not distinct from r.product_url
      and p.price_scope is not distinct from r.price_scope
      and p.unit is not distinct from r.unit
      and p.package_size_raw is not distinct from r.package_size_raw
  ) q
  order by r.ordinality;
$$;

revoke all on function public.search_product_catalog_with_quantities(
  extensions.vector, text, text, integer
) from public, anon, authenticated;
grant execute on function public.search_product_catalog_with_quantities(
  extensions.vector, text, text, integer
) to service_role;
