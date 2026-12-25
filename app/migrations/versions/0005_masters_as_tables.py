"""masters as tables

Q-18, 25 Dec 2026. The vehicle master and the driver master were one JSON value each (``rows`` on the one record of
``eee_taxi_vehicle_master`` and of ``eee_taxi_driver_master``). Each cab and each driver becomes a row of a table of
its own, copied here in the list's order. **The JSON values are read and left exactly as they are**, so the code of
before this revision still finds its masters if it is put back.
"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


# A number the list may hold: the least and the most a row may keep, and what stands in for anything else.
NUMBERS = {'part_time_share': (1, 100, 35), 'room_charge': (0, 100_000, 0)}


def _copy(bind, master: str, table, key: str) -> None:
    """The cabs or drivers of a master's JSON list, each written as a row.

    Nothing in the list can stop it: a text is cut to its column, a number out of its range takes the column's usual
    figure, and an entry with no key, or with a key met before, is left out. (On live, read the day this was written,
    every one of the 90 cabs and 344 drivers was in order; the care is for a database this has not seen.)"""
    old = sa.table(master, sa.column('id', sa.Integer), sa.column('rows', sa.JSON),
                   sa.column('updated_by', sa.String), sa.column('updated_at', sa.DateTime))
    found = bind.execute(sa.select(old.c.rows, old.c.updated_by, old.c.updated_at).where(old.c.id == 1)).first()
    if found is None or not isinstance(found.rows, list):
        return
    when = found.updated_at or datetime.now(timezone.utc).replace(tzinfo=None)
    rows, seen = [], set()
    for at, item in enumerate(found.rows):
        if not isinstance(item, dict):
            continue
        one = {'position': at, 'updated_by': found.updated_by, 'updated_at': when}
        for column in table.columns:
            if column.name in one:
                continue
            value = item.get(column.name)
            if column.name in NUMBERS:
                least, most, usual = NUMBERS[column.name]
                try:
                    number = int(value)
                except (TypeError, ValueError):
                    number = usual
                one[column.name] = number if least <= number <= most else usual
            else:
                text = '' if value is None else str(value)
                one[column.name] = text.replace('\x00', '').strip()[:column.type.length]
        if not one[key] or one[key] in seen:
            continue
        seen.add(one[key])
        rows.append(one)
    if rows:
        bind.execute(table.insert(), rows)


def upgrade() -> None:
    drivers = op.create_table('eee_taxi_drivers',
    sa.Column('driver_id', sa.String(length=40), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('truein_id', sa.String(length=40), nullable=False),
    sa.Column('mobile', sa.String(length=20), nullable=False),
    sa.Column('alternate_mobile', sa.String(length=20), nullable=False),
    sa.Column('father_name', sa.String(length=120), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('status', sa.String(length=40), nullable=False),
    sa.Column('availability', sa.String(length=40), nullable=False),
    sa.Column('branch', sa.String(length=80), nullable=False),
    sa.Column('department', sa.String(length=80), nullable=False),
    sa.Column('date_of_joining', sa.String(length=20), nullable=False),
    sa.Column('gender', sa.String(length=10), nullable=False),
    sa.Column('shift', sa.String(length=80), nullable=False),
    sa.Column('dl_number', sa.String(length=40), nullable=False),
    sa.Column('dl_expiry', sa.String(length=20), nullable=False),
    sa.Column('emergency_contact_name', sa.String(length=120), nullable=False),
    sa.Column('emergency_contact_number', sa.String(length=20), nullable=False),
    sa.Column('emergency_contact_relationship', sa.String(length=40), nullable=False),
    sa.Column('designation', sa.String(length=80), nullable=False),
    sa.Column('date_of_birth', sa.String(length=20), nullable=False),
    sa.Column('blood_group', sa.String(length=10), nullable=False),
    sa.Column('marital_status', sa.String(length=20), nullable=False),
    sa.Column('qualification', sa.String(length=80), nullable=False),
    sa.Column('category', sa.String(length=80), nullable=False),
    sa.Column('staff_type', sa.String(length=40), nullable=False),
    sa.Column('contractor', sa.String(length=120), nullable=False),
    sa.Column('deactive_reason', sa.String(length=120), nullable=False),
    sa.Column('last_working_day', sa.String(length=20), nullable=False),
    sa.Column('id_type', sa.String(length=40), nullable=False),
    sa.Column('id_number', sa.String(length=40), nullable=False),
    sa.Column('truein_photo', sa.String(length=300), nullable=False),
    sa.Column('part_time_share', sa.Integer(), nullable=False),
    sa.Column('room_charge', sa.Integer(), nullable=False),
    sa.Column('uber_name', sa.String(length=120), nullable=False),
    sa.Column('updated_by', sa.String(length=255), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('driver_id')
    )
    vehicles = op.create_table('eee_taxi_vehicles',
    sa.Column('vehicle_no', sa.String(length=20), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('make', sa.String(length=100), nullable=False),
    sa.Column('availability', sa.String(length=100), nullable=False),
    sa.Column('pollution_expiry', sa.String(length=40), nullable=False),
    sa.Column('registration_date', sa.String(length=40), nullable=False),
    sa.Column('chassis_no', sa.String(length=100), nullable=False),
    sa.Column('engine_no', sa.String(length=100), nullable=False),
    sa.Column('fitness_expiry', sa.String(length=40), nullable=False),
    sa.Column('insurance_expiry', sa.String(length=40), nullable=False),
    sa.Column('tax_expiry', sa.String(length=40), nullable=False),
    sa.Column('dispatcher', sa.String(length=40), nullable=False),
    sa.Column('customer', sa.String(length=60), nullable=False),
    sa.Column('updated_by', sa.String(length=255), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('vehicle_no')
    )
    bind = op.get_bind()
    _copy(bind, 'eee_taxi_driver_master', drivers, 'driver_id')
    _copy(bind, 'eee_taxi_vehicle_master', vehicles, 'vehicle_no')


def downgrade() -> None:
    op.drop_table('eee_taxi_vehicles')
    op.drop_table('eee_taxi_drivers')
