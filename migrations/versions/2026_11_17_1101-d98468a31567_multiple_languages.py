"""multiple_languages

Revision ID: d98468a31567
Revises: f227b009c6bc
Create Date: 2026-11-17 11:01:06.009835

"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd98468a31567'
down_revision: Union[str, Sequence[str], None] = 'f227b009c6bc'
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