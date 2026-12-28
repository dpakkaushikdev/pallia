"""the expense master and how an expense is paid

The master starts with the user's own list of 28 Dec 2026, and an expense already entered under one of those names gets
its heading.
"""
import uuid
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

HEADS = {
    "operational": ("Parking", "Puncture", "Driver Conveyance", "Client Rented Cab", "Water Bottle Client", "Dry Clean"),
    "branch": ("Electricity", "Water", "Staff Welfare", "Driver Welfare", "Office Maintenance"),
}


def upgrade() -> None:
    heads = op.create_table('eee_taxi_expense_heads',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('heading', sa.String(length=20), nullable=False),
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.String(length=255), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_by', sa.String(length=255), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    with op.batch_alter_table('eee_taxi_branch_expenses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('heading', sa.String(length=20), server_default='', nullable=False))
        batch_op.add_column(sa.Column('pay_mode', sa.String(length=10), server_default='cash', nullable=False))
        batch_op.add_column(sa.Column('pay_to', sa.String(length=160), server_default='', nullable=False))
        batch_op.add_column(sa.Column('paid_on', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('paid_ref', sa.String(length=80), server_default='', nullable=False))
        batch_op.add_column(sa.Column('paid_by', sa.String(length=255), nullable=True))

    # A second apart, so the master keeps them in the order the user gave.
    now, rows = datetime.now(timezone.utc).replace(tzinfo=None), []
    for heading, names in HEADS.items():
        for name in names:
            at = now + timedelta(seconds=len(rows))
            rows.append({"id": uuid.uuid4().hex, "heading": heading, "name": name, "active": True, "created_at": at, "updated_at": at})
    op.bulk_insert(heads, rows)
    book = sa.table("eee_taxi_branch_expenses", sa.column("heading", sa.String), sa.column("expense_type", sa.String))
    for heading, names in HEADS.items():
        op.execute(book.update().where(book.c.expense_type.in_(names)).values(heading=heading))


def downgrade() -> None:
    with op.batch_alter_table('eee_taxi_branch_expenses', schema=None) as batch_op:
        batch_op.drop_column('paid_by')
        batch_op.drop_column('paid_ref')
        batch_op.drop_column('paid_on')
        batch_op.drop_column('pay_to')
        batch_op.drop_column('pay_mode')
        batch_op.drop_column('heading')

    op.drop_table('eee_taxi_expense_heads')
