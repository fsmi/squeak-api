"""print_jobs

Revision ID: e0f516f95b5a
Revises: 24267cacf93d
Create Date: 2026-11-25 09:35:23.595877

"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e0f516f95b5a'
down_revision: Union[str, Sequence[str], None] = '24267cacf93d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

migration_name = Path(__file__).stem

BASE_SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def upgrade() -> None:
    sql_file = BASE_SQL_DIR / migration_name / "up.sql"

    with open(sql_file, encoding="utf-8") as f:
        op.execute(f.read())


def downgrade() -> None:
    sql_file = BASE_SQL_DIR / migration_name / "down.sql"

    with open(sql_file, encoding="utf-8") as f:
        op.execute(f.read())