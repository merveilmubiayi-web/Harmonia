-- Harmonia billing foundation: dual-currency CinetPay subscriptions.
-- This migration is intentionally committed to the feature branch only.
create table public.billing_plans (
  id text primary key check (id ~ '^[a-z0-9_-]{2,40}$'),
  name text not null check (char_length(name) between 2 and 80),
  description text not null default '',
  billing_period text not null default 'month' check (billing_period in ('month', 'year')),
  price_usd bigint check (price_usd is null or price_usd between 100 and 2500000),
  price_cdf bigint check (price_cdf is null or price_cdf between 100 and 2500000),
  limits jsonb not null default '{}'::jsonb,
  is_active boolean not null default false,
  display_order integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (not is_active or (price_usd is not null and price_cdf is not null))
);

create table public.billing_subscriptions (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  plan_id text not null references public.billing_plans(id) on delete restrict,
  status text not null check (status in ('active', 'canceled', 'expired')),
  currency text not null check (currency in ('USD', 'CDF')),
  started_at timestamptz not null default now(),
  expires_at timestamptz not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create unique index billing_one_active_subscription_per_org_idx
  on public.billing_subscriptions(organization_id) where status = 'active';
create index billing_subscriptions_org_status_idx
  on public.billing_subscriptions(organization_id, status, expires_at desc);

create table public.billing_payments (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references public.organizations(id) on delete cascade,
  plan_id text not null references public.billing_plans(id) on delete restrict,
  billing_period text not null check (billing_period in ('month', 'year')),
  subscription_id uuid references public.billing_subscriptions(id) on delete set null,
  provider text not null default 'cinetpay' check (provider = 'cinetpay'),
  merchant_transaction_id varchar(30) not null unique,
  provider_transaction_id text,
  amount bigint not null check (amount >= 100),
  currency text not null check (currency in ('USD', 'CDF')),
  status text not null default 'pending' check (status in ('pending', 'succeeded', 'failed')),
  notify_token_sha256 text not null,
  checkout_url text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  paid_at timestamptz
);
create index billing_payments_org_created_idx
  on public.billing_payments(organization_id, created_at desc);
create index billing_payments_status_created_idx
  on public.billing_payments(status, created_at);

-- No browser-side reads/writes: billing data is accessed only by the authenticated
-- FastAPI backend using its server-side database connection. This avoids exposing
-- payment tokens or allowing clients to activate their own subscriptions.
alter table public.billing_plans enable row level security;
alter table public.billing_subscriptions enable row level security;
alter table public.billing_payments enable row level security;

revoke all on public.billing_plans from anon, authenticated;
revoke all on public.billing_subscriptions from anon, authenticated;
revoke all on public.billing_payments from anon, authenticated;
