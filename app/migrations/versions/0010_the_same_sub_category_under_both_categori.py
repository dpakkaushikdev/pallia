"""the same sub-category under both categories, and Others under each

The user, 28 Dec 2026: "it could either be operational expense or branch expense ... better use category sub category,
both sub category will have others". A name was unique over the whole Expense master; it is unique in its category now.
"""
import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

TABLE = 'eee_taxi_expense_heads'
NEW = 'uq_eee_taxi_expense_heads_heading_name'


def _names(old_goes: bool) -> None:
    """The unique rule on the name alone had no name of its own: Postgres made one up, SQLite kept none."""
    if op.get_bind().dialect.name == 'postgresql':
        if old_goes:
            op.drop_constraint(f'{TABLE}_name_key', TABLE, type_='unique')
            op.create_unique_constraint(NEW, TABLE, ['heading', 'name'])
        else:
            op.drop_constraint(NEW, TABLE, type_='unique')
            op.create_unique_constraint(f'{TABLE}_name_key', TABLE, ['name'])
        return
    with op.batch_alter_table(TABLE, schema=None, naming_convention={'uq': 'uq_%(table_name)s_%(column_0_name)s'}) as batch_op:
        batch_op.drop_constraint(f'uq_{TABLE}_name' if old_goes else NEW, type_='unique')
        batch_op.create_unique_constraint(NEW if old_goes else f'uq_{TABLE}_name', ['heading', 'name'] if old_goes else ['name'])


def upgrade() -> None:
    _names(old_goes=True)
    heads = sa.table(TABLE, *(sa.column(name, kind) for name, kind in (
        ('id', sa.String), ('heading', sa.String), ('name', sa.String), ('active', sa.Boolean), ('created_at', sa.DateTime), ('updated_at', sa.DateTime))))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    there = {row[0] for row in op.get_bind().execute(sa.select(heads.c.heading).where(sa.func.lower(heads.c.name) == 'others'))}
    op.bulk_insert(heads, [{'id': uuid.uuid4().hex, 'heading': heading, 'name': 'Others', 'active': True, 'created_at': now, 'updated_at': now}
                           for heading in ('operational', 'branch') if heading not in there])


def downgrade() -> None:
    op.execute(sa.text(f"DELETE FROM {TABLE} WHERE name = 'Others' AND heading = 'branch'"))
    _names(old_goes=False)
