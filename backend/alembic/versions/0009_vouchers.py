"""voucher bonus isi saldo, penebusan, referral, dan akun promo di buku besar

Revision ID: 0009
Revises: 0008
"""

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.execute(
        """
        alter table ledger_accounts drop constraint ledger_accounts_kind_check;
        alter table ledger_accounts add constraint ledger_accounts_kind_check check (
            kind in ('customer_balance', 'revenue', 'clearing', 'adjustment', 'promo')
        );

        create table vouchers (
            id bigserial primary key,
            code text not null unique check (code = upper(code) and length(code) between 3 and 30),
            kind text not null check (kind in ('fixed', 'percent')),
            value integer not null check (value > 0),
            max_bonus bigint check (max_bonus is null or max_bonus > 0),
            min_topup bigint not null default 0 check (min_topup >= 0),
            valid_from date,
            valid_until date,
            usage_cap integer check (usage_cap is null or usage_cap > 0),
            active boolean not null default true,
            created_at timestamptz not null default now(),
            check (kind <> 'percent' or value <= 100),
            check (valid_until is null or valid_from is null or valid_until >= valid_from)
        );

        create table voucher_redemptions (
            voucher_id bigint not null references vouchers(id),
            customer_id bigint not null references customers(id),
            payment_id bigint references payments(id),
            bonus bigint not null check (bonus > 0),
            created_at timestamptz not null default now(),
            primary key (voucher_id, customer_id)
        );

        alter table payments add column voucher_id bigint references vouchers(id);

        alter table customers add column referral_code text unique;
        create table referrals (
            referred_id bigint primary key references customers(id),
            referrer_id bigint not null references customers(id),
            created_at timestamptz not null default now(),
            rewarded_at timestamptz,
            reward bigint,
            check (referred_id <> referrer_id)
        );
        """
    )


def downgrade() -> None:
    op.execute(
        """
        drop table if exists referrals;
        alter table customers drop column if exists referral_code;
        alter table payments drop column if exists voucher_id;
        drop table if exists voucher_redemptions;
        drop table if exists vouchers;
        delete from ledger_accounts where kind = 'promo';
        alter table ledger_accounts drop constraint ledger_accounts_kind_check;
        alter table ledger_accounts add constraint ledger_accounts_kind_check check (
            kind in ('customer_balance', 'revenue', 'clearing', 'adjustment')
        );
        """
    )
