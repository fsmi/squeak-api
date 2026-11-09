"""fotd

Revision ID: f227b009c6bc
Revises: 0505d12df6e2
Create Date: 2026-11-06 14:04:29.424389

"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f227b009c6bc'
down_revision: Union[str, Sequence[str], None] = '0505d12df6e2'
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