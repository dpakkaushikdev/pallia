"""Write the next schema revision from what the models have and the revisions do not (Q-6, 24 Dec 2026).

    python -m scripts.new_revision "a colour on the cab"

It compares ``app/models.py`` with a throwaway SQLite database built from the revisions so far, so it never reaches the
database in .env. **Read the file it writes before committing it:** a renamed column comes out as a drop and an add,
which loses the data; a NOT NULL column on a table with rows needs a ``server_default``; and Alembic does not see a
changed CHECK or a data fix, which are written by hand. The next deploy runs it on live.
"""
from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        raise SystemExit(__doc__)
    from alembic import command
    from sqlalchemy import create_engine

    from app import migrations
    message = sys.argv[1].strip()
    known = migrations.revisions()
    number = f"{int(known[-1]) + 1:04d}" if known else "0001"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine = create_engine(f"sqlite:///{Path(folder).as_posix()}/schema.db")
        if known:
            migrations.upgrade(engine)
        with engine.connect() as conn:
            config = migrations.config(conn)
            slug = re.sub(r"[^a-z0-9]+", "_", message.lower()).strip("_")[:40]
            config.set_main_option("file_template", f"{number}_{slug}")
            command.revision(config, message=message, autogenerate=True, rev_id=number)
        engine.dispose()


if __name__ == "__main__":
    main()
