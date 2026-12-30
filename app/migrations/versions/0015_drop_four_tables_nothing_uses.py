"""drop four tables nothing uses (the user, 30 Dec 2026: "check if these 4 really not impact anything if yes then delete")

- eee_taxi_platform_earnings: Uber and Rapido days to 2 Dec 2026, moved into the MIS on 3 Dec; nothing read it since.
- eee_taxi_expense_types: the expense list before the Expense master (28 Dec 2026); empty.
- invoices, lrs: the LR billing bot's, deleted 19 Dec 2026; no model, on live only. Their two foreign keys from
  external_api_events go first (every event's invoice_id and lr_id was empty; the columns stay, plain).
A copy of the four as they stood is data/backups/tables_dropped_2026-12-30.json on the PC that ran the check.
"""
import sqlalchemy as sa
from alembic import op

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None

TABLES = ("lrs", "invoices", "eee_taxi_platform_earnings", "eee_taxi_expense_types")


def upgrade() -> None:
    bind = op.get_bind()
    have = set(sa.inspect(bind).get_table_names())
    if bind.dialect.name == "postgresql" and "external_api_events" in have:
        op.execute("ALTER TABLE external_api_events DROP CONSTRAINT IF EXISTS external_api_events_invoice_id_fkey")
        op.execute("ALTER TABLE external_api_events DROP CONSTRAINT IF EXISTS external_api_events_lr_id_fkey")
    for table in TABLES:       # lrs before invoices: lrs points at invoices
        if table in have:
            op.drop_table(table)


def downgrade() -> None:
    # Not made again: nothing reads them. The copy in data/backups is the way back.
    pass
