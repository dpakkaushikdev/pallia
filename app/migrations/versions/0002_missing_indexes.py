"""Four indexes the models have and live never got: its columns came by ALTER TABLE, which made no index."""
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

INDEXES = (("eee_taxi_challans", "debit_month"), ("eee_taxi_challans", "debited_in"),
           ("eee_taxi_invoices", "route_no"), ("eee_taxi_notifications", "user_id"))


def upgrade() -> None:
    for table, column in INDEXES:
        op.create_index(f"ix_{table}_{column}", table, [column], if_not_exists=True)


def downgrade() -> None:
    pass   # 0001 has them on every database but live, so there is nothing to undo
