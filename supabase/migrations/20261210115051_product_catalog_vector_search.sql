create extension if not exists vector with schema extensions;
create extension if not exists pg_trgm with schema extensions;

create table public.product_catalog (
  record_key text primary key,
  source text not null,
  sku text not null,
  terminal_code text,
  terminal_id bigint,
  name text not null,
  name_search text not null,
  brand text,
  category_names jsonb not null default '[]'::jsonb,
  unit text,
  selling_unit text,
  package_size_raw text,
  price_vnd numeric(12,2) not null check (price_vnd > 0),
  price_basis text not null,
  price_scope text,
  quantity_status text,
  measure_role_status text,
  review_flags jsonb not null default '[]'::jsonb,
  collected_at timestamptz,
  image_url text,
  product_url text,
  embedding_model text not null,
  embedding extensions.vector(1024) not null,
  imported_at timestamptz not null default now()
);

comment on table public.product_catalog is
  'Read-only product listing snapshots with source-specific prices and local BGE-M3 embeddings.';
comment on column public.product_catalog.price_vnd is
  'Original listed price from the source snapshot. It is not a verified checkout price or a cross-store comparison.';
comment on column public.product_catalog.embedding is
  'Dense BGE-M3 embedding of the source product name and available descriptive fields.';

create index product_catalog_embedding_hnsw_idx
  on public.product_catalog using hnsw (embedding extensions.vector_cosine_ops);
create index product_catalog_name_search_trgm_idx
  on public.product_catalog using gin (name_search extensions.gin_trgm_ops);
create index product_catalog_source_sku_idx
  on public.product_catalog (source, sku);

alter table public.product_catalog enable row level security;
revoke all on table public.product_catalog from anon, authenticated;
grant select, insert, update on table public.product_catalog to service_role;

create or replace function public.search_product_catalog(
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
  search_score double precision
)
language sql
stable
security invoker
set search_path = public, extensions, pg_temp
set hnsw.ef_search = '300'
as $$
  with dense_candidates as (
    select
      p.record_key,
      1 - (p.embedding <=> p_query_embedding) as vector_similarity,
      row_number() over (order by p.embedding <=> p_query_embedding) as vector_position
    from public.product_catalog p
    where p.embedding_model = p_embedding_model
    order by p.embedding <=> p_query_embedding
    limit least(greatest(p_limit_per_source * 30, 60), 300)
  ), lexical_candidates as (
    select
      p.record_key,
      extensions.similarity(p.name_search, p_name_search) as lexical_similarity,
      row_number() over (order by extensions.similarity(p.name_search, p_name_search) desc) as lexical_position
    from public.product_catalog p
    where p.embedding_model = p_embedding_model
      and p.name_search operator(extensions.%) p_name_search
    order by p.name_search operator(extensions.<->) p_name_search
    limit least(greatest(p_limit_per_source * 30, 60), 300)
  ), candidates as (
    select
      coalesce(d.record_key, l.record_key) as record_key,
      d.vector_similarity,
      l.lexical_similarity,
      d.vector_position,
      l.lexical_position,
      coalesce(1.0 / (60 + d.vector_position), 0)
        + coalesce(1.0 / (60 + l.lexical_position), 0) as search_score
    from dense_candidates d
    full outer join lexical_candidates l using (record_key)
  ), ranked as (
    select
      p.*,
      coalesce(c.vector_similarity, 1 - (p.embedding <=> p_query_embedding)) as vector_similarity,
      c.search_score,
      row_number() over (
        partition by p.source
        order by c.search_score desc, p.record_key
      ) as source_position
    from candidates c
    join public.product_catalog p using (record_key)
  )
  select
    r.source,
    r.sku,
    r.name,
    r.brand,
    r.category_names,
    r.unit,
    r.selling_unit,
    r.package_size_raw,
    r.price_vnd,
    r.price_basis,
    r.price_scope,
    r.collected_at,
    r.image_url,
    r.product_url,
    r.quantity_status,
    r.measure_role_status,
    r.review_flags,
    r.vector_similarity,
    r.search_score::double precision
  from ranked r
  where r.source_position <= least(greatest(p_limit_per_source, 1), 10)
  order by r.source, r.source_position;
$$;

revoke all on function public.search_product_catalog(
  extensions.vector(1024), text, text, integer
) from public, anon, authenticated;
grant execute on function public.search_product_catalog(
  extensions.vector(1024), text, text, integer
) to service_role;
