"""The schema as it stood on 24 Dec 2026 (Q-6): 59 tables.

A table that is already there is left exactly as it is, indexes and all, so a database older than Alembic (live) is
adopted without a change to it: ``app.migrations.legacy`` has added any column it was missing just before. Frozen:
the schema moves by the next revision, never by editing this one.
"""
import sqlalchemy as sa
from alembic import op

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if 'eee_taxi_app_punches' not in existing:
        op.create_table('eee_taxi_app_punches',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('driver_key', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=False),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('kind', sa.String(length=3), nullable=False),
            sa.Column('day', sa.Date(), nullable=False),
            sa.Column('punched_at', sa.DateTime(), nullable=False),
            sa.Column('device_at', sa.DateTime(), nullable=True),
            sa.Column('lat', sa.Float(), nullable=True),
            sa.Column('lng', sa.Float(), nullable=True),
            sa.Column('accuracy_m', sa.Integer(), nullable=True),
            sa.Column('branch_id', sa.String(length=32), nullable=True),
            sa.Column('branch_name', sa.String(length=80), nullable=False),
            sa.Column('spot_label', sa.String(length=60), nullable=False),
            sa.Column('distance_m', sa.Integer(), nullable=True),
            sa.Column('within', sa.Boolean(), nullable=False),
            sa.Column('late', sa.Boolean(), nullable=False),
            sa.Column('note', sa.String(length=200), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('source', sa.String(length=10), nullable=False),
            sa.Column('original_at', sa.DateTime(), nullable=True),
            sa.Column('edited_by', sa.String(length=120), nullable=True),
            sa.Column('edited_at', sa.DateTime(), nullable=True),
            sa.Column('edit_reason', sa.String(length=200), nullable=False),
            sa.Column('removed', sa.Boolean(), nullable=False),
            sa.Column('removed_by', sa.String(length=120), nullable=True),
            sa.Column('removed_at', sa.DateTime(), nullable=True),
            sa.Column('remove_reason', sa.String(length=200), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_app_punches', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_app_punches_day'), ['day'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_app_punches_driver_key'), ['driver_key'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_app_punches_punched_at'), ['punched_at'], unique=False)
    if 'eee_taxi_asset_docs' not in existing:
        op.create_table('eee_taxi_asset_docs',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('kind', sa.String(length=10), nullable=False),
            sa.Column('doc_date', sa.Date(), nullable=False),
            sa.Column('bill_no', sa.String(length=60), nullable=False),
            sa.Column('vendor', sa.String(length=120), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=True),
            sa.Column('driver_code', sa.String(length=40), nullable=True),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('remarks', sa.String(length=500), nullable=False),
            sa.Column('history', sa.Boolean(), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('source', sa.String(length=16), nullable=False),
            sa.Column('source_id', sa.String(length=40), nullable=True),
            sa.Column('source_files', sa.String(length=255), nullable=True),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('source_id')
        )
        with op.batch_alter_table('eee_taxi_asset_docs', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_asset_docs_doc_date'), ['doc_date'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_asset_docs_driver_id'), ['driver_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_asset_docs_kind'), ['kind'], unique=False)
    if 'eee_taxi_asset_items' not in existing:
        op.create_table('eee_taxi_asset_items',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('category', sa.String(length=20), nullable=False),
            sa.Column('low_stock', sa.Integer(), nullable=False),
            sa.Column('active', sa.Boolean(), nullable=False),
            sa.Column('source_code', sa.String(length=20), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('name'),
            sa.UniqueConstraint('source_code')
        )
    if 'eee_taxi_batches' not in existing:
        op.create_table('eee_taxi_batches',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('status', sa.Enum('PENDING', 'PROCESSING', 'AWAITING_SIGNATURE', 'COMPLETED', 'PARTIAL', 'FAILED', name='eeetaxibatchstatus', native_enum=False, length=24), nullable=False),
            sa.Column('invoice_date', sa.Date(), nullable=False),
            sa.Column('client_profile', sa.String(length=16), server_default='pwc', nullable=False),
            sa.Column('start_suffix', sa.Integer(), nullable=False),
            sa.Column('total_rows', sa.Integer(), nullable=False),
            sa.Column('csv_filename', sa.String(length=255), nullable=True),
            sa.Column('sign_mode', sa.String(length=16), nullable=True),
            sa.Column('created_by', sa.String(length=255), nullable=True),
            sa.Column('csv_data', sa.LargeBinary(), nullable=True),
            sa.Column('calc_csv_data', sa.LargeBinary(), nullable=True),
            sa.Column('card_fare_rows', sa.JSON(), nullable=True),
            sa.Column('rates_snapshot', sa.JSON(), nullable=True),
            sa.Column('client_master_snapshot', sa.JSON(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_batches', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_batches_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_batches_status'), ['status'], unique=False)
    if 'eee_taxi_branch_expenses' not in existing:
        op.create_table('eee_taxi_branch_expenses',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('expense_date', sa.Date(), nullable=False),
            sa.Column('branch', sa.String(length=40), nullable=False),
            sa.Column('expense_type', sa.String(length=60), nullable=False),
            sa.Column('maintenance_type', sa.String(length=60), nullable=False),
            sa.Column('amount', sa.Integer(), nullable=False),
            sa.Column('bill_date', sa.Date(), nullable=True),
            sa.Column('bill_type', sa.String(length=10), nullable=False),
            sa.Column('remarks', sa.String(length=300), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=True),
            sa.Column('proof_type', sa.String(length=40), nullable=True),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('appsheet_bill', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('status', sa.String(length=10), nullable=False),
            sa.Column('entered_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('decided_by', sa.String(length=255), nullable=True),
            sa.Column('decided_at', sa.DateTime(), nullable=True),
            sa.Column('decision_note', sa.String(length=300), nullable=False),
            sa.Column('khata_id', sa.String(length=32), nullable=True),
            sa.Column('source', sa.String(length=16), nullable=False),
            sa.Column('source_id', sa.String(length=40), nullable=True),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_branch_expenses', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_branch_expenses_expense_date'), ['expense_date'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_branch_expenses_source_id'), ['source_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_branch_expenses_status'), ['status'], unique=False)
    if 'eee_taxi_branches' not in existing:
        op.create_table('eee_taxi_branches',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('active', sa.Boolean(), nullable=False),
            sa.Column('order', sa.Integer(), nullable=False),
            sa.Column('updated_by', sa.String(length=120), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('name')
        )
    if 'eee_taxi_cash_collections' not in existing:
        op.create_table('eee_taxi_cash_collections',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('collected_at', sa.DateTime(), nullable=False),
            sa.Column('branch', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=True),
            sa.Column('driver_code', sa.String(length=40), nullable=True),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('client', sa.String(length=20), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('uber_cash', sa.Integer(), nullable=False),
            sa.Column('uber_online', sa.Integer(), nullable=False),
            sa.Column('uber_order', sa.String(length=60), nullable=False),
            sa.Column('mmt_cash', sa.Integer(), nullable=False),
            sa.Column('mmt_online', sa.Integer(), nullable=False),
            sa.Column('mmt_order', sa.String(length=60), nullable=False),
            sa.Column('rapido_cash', sa.Integer(), nullable=False),
            sa.Column('rapido_online', sa.Integer(), nullable=False),
            sa.Column('rapido_order', sa.String(length=60), nullable=False),
            sa.Column('rental_cash', sa.Integer(), nullable=False),
            sa.Column('rental_online', sa.Integer(), nullable=False),
            sa.Column('rental_order', sa.String(length=60), nullable=False),
            sa.Column('parking_toll', sa.Integer(), nullable=False),
            sa.Column('misc_expense', sa.Integer(), nullable=False),
            sa.Column('remarks', sa.String(length=500), nullable=False),
            sa.Column('entered_by_name', sa.String(length=120), nullable=False),
            sa.Column('source', sa.String(length=16), nullable=False),
            sa.Column('source_id', sa.String(length=40), nullable=True),
            sa.Column('source_files', sa.String(length=1000), nullable=True),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('source_id')
        )
        with op.batch_alter_table('eee_taxi_cash_collections', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_cash_collections_client'), ['client'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_cash_collections_collected_at'), ['collected_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_cash_collections_driver_id'), ['driver_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_cash_collections_updated_at'), ['updated_at'], unique=False)
    if 'eee_taxi_challans' not in existing:
        op.create_table('eee_taxi_challans',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('challan_no', sa.String(length=40), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('offence_at', sa.DateTime(), nullable=True),
            sa.Column('location', sa.String(length=255), nullable=False),
            sa.Column('offence', sa.String(length=255), nullable=False),
            sa.Column('amount', sa.Integer(), nullable=False),
            sa.Column('status', sa.String(length=80), nullable=False),
            sa.Column('paid', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('payment_note', sa.String(length=120), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=True),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('driver_debit', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('debit_month', sa.String(length=7), nullable=True),
            sa.Column('debited_in', sa.String(length=32), nullable=True),
            sa.Column('remarks', sa.String(length=255), nullable=False),
            sa.Column('source', sa.String(length=16), nullable=False),
            sa.Column('paid_at', sa.DateTime(), nullable=True),
            sa.Column('paid_by', sa.String(length=255), nullable=True),
            sa.Column('proof_name', sa.String(length=240), nullable=True),
            sa.Column('proof_type', sa.String(length=40), nullable=True),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_challans', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_challans_challan_no'), ['challan_no'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_challans_debit_month'), ['debit_month'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_challans_debited_in'), ['debited_in'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_challans_driver_id'), ['driver_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_challans_offence_at'), ['offence_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_challans_updated_at'), ['updated_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_challans_vehicle_no'), ['vehicle_no'], unique=False)
    if 'eee_taxi_clients' not in existing:
        op.create_table('eee_taxi_clients',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('client_profile', sa.String(length=16), nullable=False),
            sa.Column('gstin', sa.String(length=15), nullable=False),
            sa.Column('entity_name', sa.String(length=255), nullable=False),
            sa.Column('address', sa.String(length=600), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('client_profile', 'gstin', name='uq_eee_taxi_client_profile_gstin')
        )
        with op.batch_alter_table('eee_taxi_clients', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_clients_client_profile'), ['client_profile'], unique=False)
    if 'eee_taxi_cost_centres' not in existing:
        op.create_table('eee_taxi_cost_centres',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('cost_centre', sa.String(length=100), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_cost_centres', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_cost_centres_vehicle_no'), ['vehicle_no'], unique=True)
    if 'eee_taxi_debit_credit_types' not in existing:
        op.create_table('eee_taxi_debit_credit_types',
            sa.Column('code', sa.String(length=10), nullable=False),
            sa.Column('amount_type', sa.String(length=10), nullable=False),
            sa.Column('sub_type', sa.String(length=10), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('amount', sa.Integer(), nullable=True),
            sa.Column('active', sa.Boolean(), nullable=False),
            sa.Column('affects_quality', sa.Boolean(), nullable=False),
            sa.Column('maintenance', sa.Boolean(), nullable=False),
            sa.Column('section', sa.String(length=16), nullable=True),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('code')
        )
    if 'eee_taxi_deleted_rows' not in existing:
        op.create_table('eee_taxi_deleted_rows',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('kind', sa.String(length=32), nullable=False),
            sa.Column('row_id', sa.String(length=64), nullable=False),
            sa.Column('label', sa.String(length=255), nullable=False),
            sa.Column('payload', sa.JSON(), nullable=False),
            sa.Column('deleted_by', sa.String(length=255), nullable=False),
            sa.Column('deleted_at', sa.DateTime(), nullable=False),
            sa.Column('restored_by', sa.String(length=255), nullable=True),
            sa.Column('restored_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_deleted_rows', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_deleted_rows_deleted_at'), ['deleted_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_deleted_rows_kind'), ['kind'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_deleted_rows_row_id'), ['row_id'], unique=False)
    if 'eee_taxi_document_audit' not in existing:
        op.create_table('eee_taxi_document_audit',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('entry_id', sa.String(length=32), nullable=False),
            sa.Column('client_profile', sa.String(length=16), nullable=False),
            sa.Column('route_no', sa.String(length=64), nullable=False),
            sa.Column('action', sa.String(length=32), nullable=False),
            sa.Column('actor', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('details', sa.JSON(), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_document_audit', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_document_audit_entry_id'), ['entry_id'], unique=False)
    if 'eee_taxi_document_entries' not in existing:
        op.create_table('eee_taxi_document_entries',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('client_profile', sa.String(length=16), nullable=False),
            sa.Column('route_no', sa.String(length=64), nullable=False),
            sa.Column('document_date', sa.Date(), nullable=True),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('is_saved', sa.Boolean(), nullable=False),
            sa.Column('edit_protected', sa.Boolean(), nullable=False),
            sa.Column('edited_by', sa.String(length=255), nullable=True),
            sa.Column('edited_at', sa.DateTime(), nullable=True),
            sa.Column('revision', sa.Integer(), nullable=False),
            sa.Column('used_revision', sa.Integer(), nullable=False),
            sa.Column('used_at', sa.DateTime(), nullable=True),
            sa.Column('used_invoice_no', sa.String(length=64), nullable=True),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('client_profile', 'route_no', name='uq_eee_document_route')
        )
        with op.batch_alter_table('eee_taxi_document_entries', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_document_entries_client_profile'), ['client_profile'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_document_entries_route_no'), ['route_no'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_document_entries_updated_at'), ['updated_at'], unique=False)
    if 'eee_taxi_driver_docs' not in existing:
        op.create_table('eee_taxi_driver_docs',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('driver_key', sa.String(length=40), nullable=False),
            sa.Column('kind', sa.String(length=20), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('source_name', sa.String(length=255), nullable=True),
            sa.Column('created_by', sa.String(length=120), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_driver_docs', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_driver_docs_driver_key'), ['driver_key'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_driver_docs_source_name'), ['source_name'], unique=False)
            batch_op.create_index('ux_eee_taxi_driver_docs_one_a_kind', ['driver_key', 'kind'], unique=True, sqlite_where=sa.text("kind != 'additional'"), postgresql_where=sa.text("kind != 'additional'"))
    if 'eee_taxi_driver_entries' not in existing:
        op.create_table('eee_taxi_driver_entries',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('entry_at', sa.DateTime(), nullable=False),
            sa.Column('branch', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=True),
            sa.Column('driver_code', sa.String(length=40), nullable=True),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('amount_type', sa.String(length=10), nullable=False),
            sa.Column('sub_type', sa.String(length=10), nullable=False),
            sa.Column('reason_code', sa.String(length=10), nullable=True),
            sa.Column('reason', sa.String(length=80), nullable=False),
            sa.Column('amount', sa.Integer(), nullable=False),
            sa.Column('advance_date', sa.Date(), nullable=True),
            sa.Column('remarks', sa.String(length=500), nullable=False),
            sa.Column('entered_by_name', sa.String(length=120), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=True),
            sa.Column('proof_type', sa.String(length=40), nullable=True),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('source_evidence', sa.String(length=255), nullable=True),
            sa.Column('settled_in', sa.String(length=32), nullable=True),
            sa.Column('settled_as', sa.String(length=12), nullable=True),
            sa.Column('section', sa.String(length=16), nullable=True),
            sa.Column('debit_month', sa.String(length=7), nullable=True),
            sa.Column('source', sa.String(length=16), nullable=False),
            sa.Column('source_id', sa.String(length=40), nullable=True),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('source_id')
        )
        with op.batch_alter_table('eee_taxi_driver_entries', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_driver_entries_amount_type'), ['amount_type'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_driver_entries_driver_id'), ['driver_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_driver_entries_entry_at'), ['entry_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_driver_entries_reason'), ['reason'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_driver_entries_updated_at'), ['updated_at'], unique=False)
    if 'eee_taxi_driver_files' not in existing:
        op.create_table('eee_taxi_driver_files',
            sa.Column('driver_key', sa.String(length=40), nullable=False),
            sa.Column('truein_id', sa.String(length=40), nullable=False),
            sa.Column('aadhaar_no', sa.String(length=20), nullable=False),
            sa.Column('dl_issue_date', sa.String(length=10), nullable=False),
            sa.Column('pan_no', sa.String(length=12), nullable=False),
            sa.Column('bank_name', sa.String(length=80), nullable=False),
            sa.Column('bank_branch', sa.String(length=80), nullable=False),
            sa.Column('account_no', sa.String(length=24), nullable=False),
            sa.Column('ifsc', sa.String(length=12), nullable=False),
            sa.Column('account_holder', sa.String(length=120), nullable=False),
            sa.Column('emergency_aadhaar', sa.String(length=20), nullable=False),
            sa.Column('proposal_date', sa.String(length=10), nullable=False),
            sa.Column('source', sa.String(length=20), nullable=False),
            sa.Column('updated_by', sa.String(length=120), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('driver_key')
        )
    if 'eee_taxi_driver_locations' not in existing:
        op.create_table('eee_taxi_driver_locations',
            sa.Column('driver_key', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=False),
            sa.Column('lat', sa.Float(), nullable=False),
            sa.Column('lng', sa.Float(), nullable=False),
            sa.Column('accuracy_m', sa.Integer(), nullable=False),
            sa.Column('at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('driver_key')
        )
    if 'eee_taxi_driver_master' not in existing:
        op.create_table('eee_taxi_driver_master',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('rows', sa.JSON(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('synced_at', sa.DateTime(), nullable=True),
            sa.Column('sync_error', sa.String(length=255), nullable=True),
            sa.Column('attendance', sa.JSON(), nullable=True),
            sa.Column('attendance_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
    if 'eee_taxi_expense_types' not in existing:
        op.create_table('eee_taxi_expense_types',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('names', sa.JSON(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
    if 'eee_taxi_gate_entries' not in existing:
        op.create_table('eee_taxi_gate_entries',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('driver_key', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=False),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('status', sa.String(length=4), nullable=False),
            sa.Column('out_at', sa.DateTime(), nullable=False),
            sa.Column('out_by', sa.String(length=255), nullable=False),
            sa.Column('in_at', sa.DateTime(), nullable=True),
            sa.Column('in_by', sa.String(length=255), nullable=True),
            sa.Column('kms_out', sa.Float(), nullable=True),
            sa.Column('kms_out_manual', sa.Float(), nullable=True),
            sa.Column('soc_out', sa.Integer(), nullable=True),
            sa.Column('soc_out_manual', sa.Integer(), nullable=True),
            sa.Column('kms_in', sa.Float(), nullable=True),
            sa.Column('kms_in_manual', sa.Float(), nullable=True),
            sa.Column('soc_in', sa.Integer(), nullable=True),
            sa.Column('soc_in_manual', sa.Integer(), nullable=True),
            sa.Column('checks_out', sa.JSON(), nullable=False),
            sa.Column('checks_in', sa.JSON(), nullable=False),
            sa.Column('remarks_out', sa.String(length=300), nullable=False),
            sa.Column('remarks_in', sa.String(length=300), nullable=False),
            sa.Column('source', sa.String(length=16), nullable=False),
            sa.Column('source_id', sa.String(length=40), nullable=True),
            sa.Column('appsheet_photos', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_gate_entries', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_gate_entries_driver_key'), ['driver_key'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_gate_entries_out_at'), ['out_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_gate_entries_source_id'), ['source_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_gate_entries_status'), ['status'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_gate_entries_vehicle_no'), ['vehicle_no'], unique=False)
    if 'eee_taxi_job_cards' not in existing:
        op.create_table('eee_taxi_job_cards',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('number', sa.String(length=20), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=True),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('category', sa.String(length=60), nullable=False),
            sa.Column('complaint', sa.Text(), nullable=False),
            sa.Column('odometer', sa.Integer(), nullable=True),
            sa.Column('type', sa.String(length=10), nullable=False),
            sa.Column('workshop_id', sa.String(length=32), nullable=True),
            sa.Column('workshop_name', sa.String(length=80), nullable=False),
            sa.Column('status', sa.String(length=10), nullable=False),
            sa.Column('opened_at', sa.DateTime(), nullable=False),
            sa.Column('at_workshop_at', sa.DateTime(), nullable=True),
            sa.Column('ready_at', sa.DateTime(), nullable=True),
            sa.Column('closed_at', sa.DateTime(), nullable=True),
            sa.Column('closed_by', sa.String(length=120), nullable=True),
            sa.Column('verdict', sa.String(length=10), nullable=False),
            sa.Column('remarks', sa.Text(), nullable=False),
            sa.Column('bill_no', sa.String(length=60), nullable=False),
            sa.Column('bill_date', sa.Date(), nullable=True),
            sa.Column('bill_amount', sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column('bill_gst', sa.Boolean(), nullable=False),
            sa.Column('bill_standing', sa.String(length=10), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('cost_total', sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column('request_id', sa.String(length=32), nullable=True),
            sa.Column('created_by', sa.String(length=120), nullable=False),
            sa.Column('updated_by', sa.String(length=120), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('number')
        )
        with op.batch_alter_table('eee_taxi_job_cards', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_job_cards_opened_at'), ['opened_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_job_cards_status'), ['status'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_job_cards_vehicle_no'), ['vehicle_no'], unique=False)
    if 'eee_taxi_job_runs' not in existing:
        op.create_table('eee_taxi_job_runs',
            sa.Column('name', sa.String(length=40), nullable=False),
            sa.Column('started_at', sa.DateTime(), nullable=False),
            sa.Column('finished_at', sa.DateTime(), nullable=True),
            sa.Column('note', sa.String(length=255), nullable=False),
            sa.PrimaryKeyConstraint('name')
        )
    if 'eee_taxi_khata' not in existing:
        op.create_table('eee_taxi_khata',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('entry_date', sa.Date(), nullable=False),
            sa.Column('kind', sa.String(length=4), nullable=False),
            sa.Column('category', sa.String(length=60), nullable=False),
            sa.Column('amount', sa.Integer(), nullable=False),
            sa.Column('branch', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=False),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('remarks', sa.String(length=300), nullable=False),
            sa.Column('ref_type', sa.String(length=16), nullable=False),
            sa.Column('ref_id', sa.String(length=32), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=True),
            sa.Column('proof_type', sa.String(length=40), nullable=True),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_khata', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_khata_driver_id'), ['driver_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_khata_entry_date'), ['entry_date'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_khata_ref_type'), ['ref_type'], unique=False)
    if 'eee_taxi_maint_files' not in existing:
        op.create_table('eee_taxi_maint_files',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('ref_kind', sa.String(length=10), nullable=False),
            sa.Column('ref_id', sa.String(length=32), nullable=False),
            sa.Column('job_card_id', sa.String(length=32), nullable=True),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_maint_files', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_maint_files_job_card_id'), ['job_card_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_maint_files_ref_id'), ['ref_id'], unique=False)
    if 'eee_taxi_maint_requests' not in existing:
        op.create_table('eee_taxi_maint_requests',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('category', sa.String(length=60), nullable=False),
            sa.Column('complaint', sa.Text(), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=True),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('odometer', sa.Integer(), nullable=True),
            sa.Column('raised_by', sa.String(length=120), nullable=False),
            sa.Column('raised_user_id', sa.String(length=32), nullable=True),
            sa.Column('status', sa.String(length=10), nullable=False),
            sa.Column('decided_by', sa.String(length=120), nullable=True),
            sa.Column('decided_at', sa.DateTime(), nullable=True),
            sa.Column('decision_note', sa.String(length=300), nullable=False),
            sa.Column('job_card_id', sa.String(length=32), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_maint_requests', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_maint_requests_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_maint_requests_driver_id'), ['driver_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_maint_requests_status'), ['status'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_maint_requests_vehicle_no'), ['vehicle_no'], unique=False)
    if 'eee_taxi_maint_settings' not in existing:
        op.create_table('eee_taxi_maint_settings',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('categories', sa.JSON(), nullable=False),
            sa.Column('updated_by', sa.String(length=120), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
    if 'eee_taxi_mis_clients' not in existing:
        op.create_table('eee_taxi_mis_clients',
            sa.Column('name', sa.String(length=32), nullable=False),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('name')
        )
    if 'eee_taxi_mis_trips' not in existing:
        op.create_table('eee_taxi_mis_trips',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('company_name', sa.String(length=32), nullable=False),
            sa.Column('route_no', sa.String(length=64), nullable=True),
            sa.Column('trip_date', sa.Date(), nullable=False),
            sa.Column('data', sa.JSON(), nullable=False),
            sa.Column('source', sa.String(length=16), nullable=False),
            sa.Column('in_pipeline', sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_mis_trips', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_mis_trips_company_name'), ['company_name'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_mis_trips_route_no'), ['route_no'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_mis_trips_trip_date'), ['trip_date'], unique=False)
    if 'eee_taxi_notifications' not in existing:
        op.create_table('eee_taxi_notifications',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('driver_key', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=False),
            sa.Column('user_id', sa.String(length=32), nullable=True),
            sa.Column('kind', sa.String(length=20), nullable=False),
            sa.Column('title', sa.String(length=160), nullable=False),
            sa.Column('text', sa.String(length=400), nullable=False),
            sa.Column('ref_id', sa.String(length=32), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('seen_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_notifications', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_notifications_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_notifications_driver_key'), ['driver_key'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_notifications_user_id'), ['user_id'], unique=False)
    if 'eee_taxi_platform_earnings' not in existing:
        op.create_table('eee_taxi_platform_earnings',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('platform', sa.String(length=8), nullable=False),
            sa.Column('day', sa.Date(), nullable=False),
            sa.Column('driver_key', sa.String(length=80), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=True),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('driver_phone', sa.String(length=20), nullable=False),
            sa.Column('earnings', sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column('hours', sa.Numeric(precision=8, scale=2), nullable=False),
            sa.Column('trips', sa.Integer(), nullable=True),
            sa.Column('details', sa.JSON(), nullable=False),
            sa.Column('source', sa.String(length=16), nullable=False),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('platform', 'day', 'driver_key', name='uq_eee_platform_day_driver')
        )
        with op.batch_alter_table('eee_taxi_platform_earnings', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_platform_earnings_day'), ['day'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_platform_earnings_driver_id'), ['driver_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_platform_earnings_platform'), ['platform'], unique=False)
    if 'eee_taxi_rate_card' not in existing:
        op.create_table('eee_taxi_rate_card',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('rates', sa.JSON(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('edit_password_hash', sa.String(length=255), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
    if 'eee_taxi_rental_assignments' not in existing:
        op.create_table('eee_taxi_rental_assignments',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('driver_key', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=False),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('from_date', sa.Date(), nullable=False),
            sa.Column('to_date', sa.Date(), nullable=True),
            sa.Column('reason', sa.String(length=80), nullable=False),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('closed_by', sa.String(length=255), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_rental_assignments', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_rental_assignments_driver_key'), ['driver_key'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_rental_assignments_vehicle_no'), ['vehicle_no'], unique=False)
    if 'eee_taxi_rental_drivers' not in existing:
        op.create_table('eee_taxi_rental_drivers',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('driver_key', sa.String(length=40), nullable=False),
            sa.Column('driver_id', sa.String(length=40), nullable=False),
            sa.Column('driver_name', sa.String(length=120), nullable=False),
            sa.Column('deposit_amount', sa.Integer(), nullable=False),
            sa.Column('deposit_paid_on', sa.Date(), nullable=True),
            sa.Column('deposit_note', sa.String(length=200), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=True),
            sa.Column('proof_type', sa.String(length=40), nullable=True),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('vehicle_no', sa.String(length=20), nullable=True),
            sa.Column('assigned_on', sa.Date(), nullable=True),
            sa.Column('refund_amount', sa.Integer(), server_default='0', nullable=False),
            sa.Column('refunded_on', sa.Date(), nullable=True),
            sa.Column('refund_note', sa.String(length=200), server_default='', nullable=False),
            sa.Column('created_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_rental_drivers', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_rental_drivers_driver_key'), ['driver_key'], unique=True)
            batch_op.create_index(batch_op.f('ix_eee_taxi_rental_drivers_vehicle_no'), ['vehicle_no'], unique=False)
    if 'eee_taxi_salary_adjustments' not in existing:
        op.create_table('eee_taxi_salary_adjustments',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('month', sa.String(length=7), nullable=False),
            sa.Column('truein_id', sa.String(length=40), nullable=False),
            sa.Column('amount', sa.Integer(), nullable=False),
            sa.Column('remark', sa.String(length=500), nullable=False),
            sa.Column('adjusted_by', sa.String(length=255), nullable=False),
            sa.Column('adjusted_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('month', 'truein_id', name='uq_salary_adjustment_month_driver')
        )
        with op.batch_alter_table('eee_taxi_salary_adjustments', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_salary_adjustments_month'), ['month'], unique=False)
    if 'eee_taxi_salary_grants' not in existing:
        op.create_table('eee_taxi_salary_grants',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('month', sa.String(length=7), nullable=False),
            sa.Column('truein_id', sa.String(length=40), nullable=False),
            sa.Column('remark', sa.String(length=500), nullable=False),
            sa.Column('granted_by', sa.String(length=255), nullable=False),
            sa.Column('granted_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('month', 'truein_id', name='uq_salary_grant_month_driver')
        )
        with op.batch_alter_table('eee_taxi_salary_grants', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_salary_grants_month'), ['month'], unique=False)
    if 'eee_taxi_salary_months' not in existing:
        op.create_table('eee_taxi_salary_months',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('month', sa.String(length=7), nullable=False),
            sa.Column('status', sa.String(length=12), nullable=False),
            sa.Column('sheet', sa.JSON(), nullable=False),
            sa.Column('net_pay', sa.Integer(), nullable=False),
            sa.Column('challan_debit', sa.Integer(), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=True),
            sa.Column('proof_type', sa.String(length=40), nullable=True),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('submitted_by', sa.String(length=255), nullable=False),
            sa.Column('submitted_at', sa.DateTime(), nullable=False),
            sa.Column('reopened_by', sa.String(length=255), nullable=True),
            sa.Column('reopened_at', sa.DateTime(), nullable=True),
            sa.Column('reopen_reason', sa.String(length=255), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_salary_months', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_salary_months_month'), ['month'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_salary_months_status'), ['status'], unique=False)
    if 'eee_taxi_shifts' not in existing:
        op.create_table('eee_taxi_shifts',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('start', sa.String(length=5), nullable=False),
            sa.Column('end', sa.String(length=5), nullable=False),
            sa.Column('hours', sa.Integer(), nullable=False),
            sa.Column('weekly_offs', sa.Integer(), nullable=False),
            sa.Column('active', sa.Boolean(), nullable=False),
            sa.Column('order', sa.Integer(), nullable=False),
            sa.Column('updated_by', sa.String(length=120), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('name')
        )
    if 'eee_taxi_spare_docs' not in existing:
        op.create_table('eee_taxi_spare_docs',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('kind', sa.String(length=10), nullable=False),
            sa.Column('doc_date', sa.Date(), nullable=False),
            sa.Column('bill_no', sa.String(length=60), nullable=False),
            sa.Column('vendor', sa.String(length=120), nullable=False),
            sa.Column('job_card_id', sa.String(length=32), nullable=True),
            sa.Column('job_number', sa.String(length=20), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('remarks', sa.String(length=500), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('created_by', sa.String(length=120), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=120), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_spare_docs', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_spare_docs_doc_date'), ['doc_date'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_spare_docs_job_card_id'), ['job_card_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_spare_docs_kind'), ['kind'], unique=False)
    if 'eee_taxi_spare_items' not in existing:
        op.create_table('eee_taxi_spare_items',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('category', sa.String(length=40), nullable=False),
            sa.Column('unit', sa.String(length=20), nullable=False),
            sa.Column('part_no', sa.String(length=60), nullable=False),
            sa.Column('low_stock', sa.Integer(), nullable=False),
            sa.Column('active', sa.Boolean(), nullable=False),
            sa.Column('updated_by', sa.String(length=120), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('name')
        )
    if 'eee_taxi_user_groups' not in existing:
        op.create_table('eee_taxi_user_groups',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('name', sa.String(length=60), nullable=False),
            sa.Column('note', sa.String(length=300), nullable=True),
            sa.Column('rights', sa.JSON(), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('name')
        )
    if 'eee_taxi_vehicle_days' not in existing:
        op.create_table('eee_taxi_vehicle_days',
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('day', sa.Date(), nullable=False),
            sa.Column('distance_km', sa.Float(), nullable=False),
            sa.Column('start_odo', sa.Float(), nullable=True),
            sa.Column('end_odo', sa.Float(), nullable=True),
            sa.Column('points', sa.Integer(), nullable=False),
            sa.Column('source', sa.String(length=8), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('vehicle_no', 'day')
        )
    if 'eee_taxi_vehicle_docs' not in existing:
        op.create_table('eee_taxi_vehicle_docs',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('kind', sa.String(length=20), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('source_name', sa.String(length=255), nullable=True),
            sa.Column('created_by', sa.String(length=120), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_vehicle_docs', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_vehicle_docs_source_name'), ['source_name'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_vehicle_docs_vehicle_no'), ['vehicle_no'], unique=False)
            batch_op.create_index('ux_eee_taxi_vehicle_docs_one_a_kind', ['vehicle_no', 'kind'], unique=True, sqlite_where=sa.text("kind != 'other'"), postgresql_where=sa.text("kind != 'other'"))
    if 'eee_taxi_vehicle_master' not in existing:
        op.create_table('eee_taxi_vehicle_master',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('rows', sa.JSON(), nullable=False),
            sa.Column('dispatchers', sa.JSON(), nullable=True),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
    if 'eee_taxi_vehicle_points' not in existing:
        op.create_table('eee_taxi_vehicle_points',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('at', sa.DateTime(), nullable=False),
            sa.Column('lat', sa.Float(), nullable=False),
            sa.Column('lng', sa.Float(), nullable=False),
            sa.Column('speed', sa.Float(), nullable=True),
            sa.Column('ignition', sa.Boolean(), nullable=True),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_vehicle_points', schema=None) as batch_op:
            batch_op.create_index('ix_eee_taxi_vehicle_points_cab_time', ['vehicle_no', 'at'], unique=False)
    if 'eee_taxi_vehicle_state' not in existing:
        op.create_table('eee_taxi_vehicle_state',
            sa.Column('vehicle_no', sa.String(length=20), nullable=False),
            sa.Column('lat', sa.Float(), nullable=True),
            sa.Column('lng', sa.Float(), nullable=True),
            sa.Column('speed', sa.Float(), nullable=True),
            sa.Column('heading', sa.Float(), nullable=True),
            sa.Column('ignition', sa.Boolean(), nullable=True),
            sa.Column('seen_at', sa.DateTime(), nullable=True),
            sa.Column('dev_battery', sa.Float(), nullable=True),
            sa.Column('veh_battery', sa.Float(), nullable=True),
            sa.Column('soc', sa.Integer(), nullable=True),
            sa.Column('odometer', sa.Float(), nullable=True),
            sa.Column('dte', sa.Integer(), nullable=True),
            sa.Column('charging', sa.Boolean(), nullable=True),
            sa.Column('fast_charge', sa.Boolean(), nullable=True),
            sa.Column('ttc_minutes', sa.Integer(), nullable=True),
            sa.Column('battery_temp', sa.Float(), nullable=True),
            sa.Column('can_at', sa.DateTime(), nullable=True),
            sa.Column('source', sa.String(length=8), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.Column('place', sa.String(length=200), nullable=True),
            sa.Column('place_lat', sa.Float(), nullable=True),
            sa.Column('place_lng', sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint('vehicle_no')
        )
    if 'eee_taxi_workshops' not in existing:
        op.create_table('eee_taxi_workshops',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('phone', sa.String(length=20), nullable=False),
            sa.Column('address', sa.String(length=200), nullable=False),
            sa.Column('note', sa.String(length=200), nullable=False),
            sa.Column('active', sa.Boolean(), nullable=False),
            sa.Column('order', sa.Integer(), nullable=False),
            sa.Column('updated_by', sa.String(length=120), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('name')
        )
    if 'pallia_vehicle_master' not in existing:
        op.create_table('pallia_vehicle_master',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('vehicles', sa.JSON(), nullable=False),
            sa.Column('api_rates', sa.JSON(), nullable=True),
            sa.Column('api_rates_updated_by', sa.String(length=255), nullable=True),
            sa.Column('api_rates_updated_at', sa.DateTime(), nullable=True),
            sa.Column('wallet_balance', sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column('updated_by', sa.String(length=255), nullable=True),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
    if 'users' not in existing:
        op.create_table('users',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('email', sa.String(length=255), nullable=False),
            sa.Column('full_name', sa.String(length=128), nullable=True),
            sa.Column('hashed_password', sa.String(length=256), nullable=False),
            sa.Column('role', sa.Enum('ADMIN', 'USER', name='userrole', native_enum=False, length=16), nullable=False),
            sa.Column('permissions', sa.JSON(), nullable=True),
            sa.Column('is_active', sa.Boolean(), nullable=False),
            sa.Column('last_login', sa.DateTime(), nullable=True),
            sa.Column('driver_id', sa.String(length=40), nullable=True),
            sa.Column('driver_password', sa.String(length=128), nullable=True),
            sa.Column('failed_logins', sa.Integer(), server_default='0', nullable=False),
            sa.Column('locked_until', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('users', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_users_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_users_driver_id'), ['driver_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_users_email'), ['email'], unique=True)
            batch_op.create_index(batch_op.f('ix_users_role'), ['role'], unique=False)
    if 'api_usage_events' not in existing:
        op.create_table('api_usage_events',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('user_id', sa.String(length=32), nullable=True),
            sa.Column('path', sa.String(length=256), nullable=False),
            sa.Column('method', sa.String(length=10), nullable=False),
            sa.Column('status_code', sa.Integer(), nullable=False),
            sa.Column('duration_ms', sa.Integer(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('api_usage_events', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_api_usage_events_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_api_usage_events_user_id'), ['user_id'], unique=False)
    if 'eee_taxi_asset_lines' not in existing:
        op.create_table('eee_taxi_asset_lines',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('doc_id', sa.String(length=32), nullable=False),
            sa.Column('item_id', sa.String(length=32), nullable=False),
            sa.Column('quantity', sa.Integer(), nullable=False),
            sa.Column('amount', sa.Numeric(precision=12, scale=2), nullable=False),
            sa.ForeignKeyConstraint(['doc_id'], ['eee_taxi_asset_docs.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['item_id'], ['eee_taxi_asset_items.id'], ),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_asset_lines', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_asset_lines_doc_id'), ['doc_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_asset_lines_item_id'), ['item_id'], unique=False)
    if 'eee_taxi_branch_spots' not in existing:
        op.create_table('eee_taxi_branch_spots',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('branch_id', sa.String(length=32), nullable=False),
            sa.Column('label', sa.String(length=60), nullable=False),
            sa.Column('lat', sa.Float(), nullable=False),
            sa.Column('lng', sa.Float(), nullable=False),
            sa.Column('radius_m', sa.Integer(), nullable=False),
            sa.Column('order', sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(['branch_id'], ['eee_taxi_branches.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_branch_spots', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_branch_spots_branch_id'), ['branch_id'], unique=False)
    if 'eee_taxi_cash_files' not in existing:
        op.create_table('eee_taxi_cash_files',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('collection_id', sa.String(length=32), nullable=False),
            sa.Column('kind', sa.String(length=10), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['collection_id'], ['eee_taxi_cash_collections.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_cash_files', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_cash_files_collection_id'), ['collection_id'], unique=False)
    if 'eee_taxi_document_files' not in existing:
        op.create_table('eee_taxi_document_files',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('entry_id', sa.String(length=32), nullable=False),
            sa.Column('category', sa.String(length=32), nullable=False),
            sa.Column('filename', sa.String(length=255), nullable=False),
            sa.Column('content_type', sa.String(length=64), nullable=False),
            sa.Column('size', sa.Integer(), nullable=False),
            sa.Column('sha256', sa.String(length=64), nullable=False),
            sa.Column('data', sa.LargeBinary(), nullable=False),
            sa.Column('storage_key', sa.String(length=255), nullable=True),
            sa.Column('uploaded_by', sa.String(length=255), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['entry_id'], ['eee_taxi_document_entries.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint('entry_id', 'category', 'sha256', name='uq_eee_document_file')
        )
        with op.batch_alter_table('eee_taxi_document_files', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_document_files_entry_id'), ['entry_id'], unique=False)
    if 'eee_taxi_gate_files' not in existing:
        op.create_table('eee_taxi_gate_files',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('entry_id', sa.String(length=32), nullable=False),
            sa.Column('phase', sa.String(length=4), nullable=False),
            sa.Column('kind', sa.String(length=20), nullable=False),
            sa.Column('proof_name', sa.String(length=240), nullable=False),
            sa.Column('proof_type', sa.String(length=40), nullable=False),
            sa.Column('proof_key', sa.String(length=255), nullable=True),
            sa.Column('proof_data', sa.LargeBinary(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['entry_id'], ['eee_taxi_gate_entries.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_gate_files', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_gate_files_entry_id'), ['entry_id'], unique=False)
    if 'eee_taxi_invoices' not in existing:
        op.create_table('eee_taxi_invoices',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('batch_id', sa.String(length=32), nullable=False),
            sa.Column('row_index', sa.Integer(), nullable=False),
            sa.Column('seq', sa.Integer(), nullable=True),
            sa.Column('route_no', sa.String(length=64), nullable=True),
            sa.Column('invoice_no', sa.String(length=32), nullable=True),
            sa.Column('entity_name', sa.String(length=255), nullable=True),
            sa.Column('client_gstin', sa.String(length=20), nullable=True),
            sa.Column('booking_type', sa.String(length=16), nullable=True),
            sa.Column('status', sa.Enum('PENDING', 'GENERATING', 'AWAITING_SIGNATURE', 'DONE', 'FAILED', name='eeetaxiinvoicestatus', native_enum=False, length=24), nullable=False),
            sa.Column('pdf_path', sa.String(length=512), nullable=True),
            sa.Column('signed_pdf_path', sa.String(length=512), nullable=True),
            sa.Column('pdf_data', sa.LargeBinary(), nullable=True),
            sa.Column('signed_pdf_data', sa.LargeBinary(), nullable=True),
            sa.Column('signed_invoice_data', sa.LargeBinary(), nullable=True),
            sa.Column('pdf_key', sa.String(length=255), nullable=True),
            sa.Column('signed_pdf_key', sa.String(length=255), nullable=True),
            sa.Column('signed_invoice_key', sa.String(length=255), nullable=True),
            sa.Column('document_zip_data', sa.LargeBinary(), nullable=True),
            sa.Column('sig_box', sa.JSON(), nullable=True),
            sa.Column('tally_exported_at', sa.DateTime(), nullable=True),
            sa.Column('generating_at', sa.DateTime(), nullable=True),
            sa.Column('error_message', sa.Text(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['batch_id'], ['eee_taxi_batches.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_invoices', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_invoices_batch_id'), ['batch_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_invoices_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_invoices_route_no'), ['route_no'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_invoices_status'), ['status'], unique=False)
    if 'eee_taxi_job_card_lines' not in existing:
        op.create_table('eee_taxi_job_card_lines',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('job_card_id', sa.String(length=32), nullable=False),
            sa.Column('kind', sa.String(length=10), nullable=False),
            sa.Column('description', sa.String(length=200), nullable=False),
            sa.Column('quantity', sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column('amount', sa.Numeric(precision=12, scale=2), nullable=False),
            sa.Column('order', sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(['job_card_id'], ['eee_taxi_job_cards.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_job_card_lines', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_job_card_lines_job_card_id'), ['job_card_id'], unique=False)
    if 'eee_taxi_spare_lines' not in existing:
        op.create_table('eee_taxi_spare_lines',
            sa.Column('id', sa.String(length=32), nullable=False),
            sa.Column('doc_id', sa.String(length=32), nullable=False),
            sa.Column('item_id', sa.String(length=32), nullable=False),
            sa.Column('quantity', sa.Integer(), nullable=False),
            sa.Column('amount', sa.Numeric(precision=12, scale=2), nullable=False),
            sa.ForeignKeyConstraint(['doc_id'], ['eee_taxi_spare_docs.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('eee_taxi_spare_lines', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_eee_taxi_spare_lines_doc_id'), ['doc_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_eee_taxi_spare_lines_item_id'), ['item_id'], unique=False)
    if 'external_api_events' not in existing:
        op.create_table('external_api_events',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('api_name', sa.String(length=32), nullable=False),
            sa.Column('model', sa.String(length=64), nullable=True),
            sa.Column('success', sa.Boolean(), nullable=False),
            sa.Column('user_id', sa.String(length=32), nullable=True),
            sa.Column('error_message', sa.Text(), nullable=True),
            sa.Column('duration_ms', sa.Integer(), nullable=True),
            sa.Column('charge_amount', sa.Numeric(precision=12, scale=2), nullable=True),
            sa.Column('lr_id', sa.String(length=36), nullable=True),
            sa.Column('invoice_id', sa.String(length=36), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id')
        )
        with op.batch_alter_table('external_api_events', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_external_api_events_api_name'), ['api_name'], unique=False)
            batch_op.create_index(batch_op.f('ix_external_api_events_created_at'), ['created_at'], unique=False)
            batch_op.create_index(batch_op.f('ix_external_api_events_invoice_id'), ['invoice_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_external_api_events_lr_id'), ['lr_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_external_api_events_user_id'), ['user_id'], unique=False)


def downgrade() -> None:
    raise RuntimeError("0001 is the whole database: there is nothing to go back to but a backup")
