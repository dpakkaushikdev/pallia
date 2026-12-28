"""the super admin, money asked for and the proof of a payment

Nobody is the super admin until the flag is set on an account: it is false on every one there is.
"""
import sqlalchemy as sa
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('eee_taxi_cash_requests',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('amount', sa.Integer(), nullable=False),
    sa.Column('reason', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('asked_by', sa.String(length=255), nullable=False),
    sa.Column('asked_at', sa.DateTime(), nullable=False),
    sa.Column('decided_by', sa.String(length=255), nullable=True),
    sa.Column('decided_at', sa.DateTime(), nullable=True),
    sa.Column('decision_note', sa.String(length=300), nullable=False),
    sa.Column('khata_id', sa.String(length=32), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('eee_taxi_cash_requests', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_eee_taxi_cash_requests_status'), ['status'], unique=False)

    with op.batch_alter_table('eee_taxi_branch_expenses', schema=None) as batch_op:
        batch_op.add_column(sa.Column('pay_proof_name', sa.String(length=240), nullable=True))
        batch_op.add_column(sa.Column('pay_proof_type', sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column('pay_proof_key', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('pay_proof_data', sa.LargeBinary(), nullable=True))

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_super', sa.Boolean(), server_default=sa.false(), nullable=False))



def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('is_super')

    with op.batch_alter_table('eee_taxi_branch_expenses', schema=None) as batch_op:
        batch_op.drop_column('pay_proof_data')
        batch_op.drop_column('pay_proof_key')
        batch_op.drop_column('pay_proof_type')
        batch_op.drop_column('pay_proof_name')

    with op.batch_alter_table('eee_taxi_cash_requests', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_eee_taxi_cash_requests_status'))

    op.drop_table('eee_taxi_cash_requests')
