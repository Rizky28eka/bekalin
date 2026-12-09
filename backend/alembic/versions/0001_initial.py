"""skema awal: pelanggan, paket, pesanan, buku besar, percakapan

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None

UPGRADE_SQL = """
create table customers (
    id bigserial primary key,
    phone text not null unique,
    name text not null,
    address text,
    opted_out_reminders boolean not null default false,
    created_at timestamptz not null default now()
);

create table plans (
    id bigserial primary key,
    code text not null unique,
    name text not null,
    meal_type text not null check (meal_type in ('breakfast', 'lunch_box', 'both')),
    daily_price bigint not null check (daily_price > 0),
    active boolean not null default true
);

create table ledger_accounts (
    id bigserial primary key,
    code text not null unique,
    kind text not null check (
        kind in ('customer_balance', 'revenue', 'clearing', 'adjustment')
    ),
    customer_id bigint references customers(id)
);

create table ledger_transactions (
    id bigserial primary key,
    kind text not null,
    reason text,
    idempotency_key text unique,
    created_at timestamptz not null default now()
);

create table ledger_entries (
    id bigserial primary key,
    transaction_id bigint not null references ledger_transactions(id),
    account_id bigint not null references ledger_accounts(id),
    amount bigint not null check (amount <> 0)
);
create index ledger_entries_account_idx on ledger_entries(account_id);
create index ledger_entries_txn_idx on ledger_entries(transaction_id);

create table orders (
    id bigserial primary key,
    customer_id bigint not null references customers(id),
    plan_id bigint not null references plans(id),
    delivery_date date not null,
    quantity integer not null check (quantity between 1 and 50),
    unit_price bigint not null check (unit_price > 0),
    status text not null check (
        status in ('placed', 'confirmed', 'held', 'released', 'skipped', 'cancelled')
    ),
    charge_txn_id bigint references ledger_transactions(id),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create unique index orders_one_active_per_day
    on orders(customer_id, plan_id, delivery_date)
    where status in ('placed', 'confirmed', 'held');
create index orders_delivery_date_idx on orders(delivery_date);

create table conversations (
    id bigserial primary key,
    phone text not null unique,
    customer_id bigint references customers(id),
    state text not null default 'idle',
    context json not null default '{}',
    misunderstood_count integer not null default 0,
    handed_over boolean not null default false,
    last_inbound_at timestamptz,
    updated_at timestamptz not null default now()
);

create table inbound_messages (
    id bigserial primary key,
    provider_message_id text not null unique,
    phone text not null,
    body text not null,
    received_at timestamptz not null default now()
);

create table audit_log (
    id bigserial primary key,
    actor text not null,
    action text not null,
    details json not null default '{}',
    created_at timestamptz not null default now()
);

-- Buku besar hanya boleh ditambah.
create function ledger_forbid_change() returns trigger language plpgsql as $$
begin
    raise exception 'buku besar hanya boleh ditambah (% pada %)', tg_op, tg_table_name;
end $$;

create trigger ledger_entries_append_only
    before update or delete on ledger_entries
    for each row execute function ledger_forbid_change();
create trigger ledger_transactions_append_only
    before update or delete on ledger_transactions
    for each row execute function ledger_forbid_change();

-- Setiap transaksi wajib berjumlah nol dan punya minimal dua entri, diperiksa saat commit.
create function ledger_check_balanced() returns trigger language plpgsql as $$
declare
    total bigint;
    n integer;
begin
    select coalesce(sum(amount), 0), count(*) into total, n
    from ledger_entries where transaction_id = new.transaction_id;
    if total <> 0 or n < 2 then
        raise exception 'transaksi % tidak seimbang (jumlah %, entri %)',
            new.transaction_id, total, n;
    end if;
    return null;
end $$;

create constraint trigger ledger_entries_balanced
    after insert on ledger_entries
    deferrable initially deferred
    for each row execute function ledger_check_balanced();
"""

DOWNGRADE_SQL = """
drop table if exists audit_log, inbound_messages, conversations, orders, ledger_entries,
    ledger_transactions, ledger_accounts, plans, customers cascade;
drop function if exists ledger_forbid_change() cascade;
drop function if exists ledger_check_balanced() cascade;
"""


def upgrade() -> None:
    op.execute(UPGRADE_SQL)


def downgrade() -> None:
    op.execute(DOWNGRADE_SQL)
