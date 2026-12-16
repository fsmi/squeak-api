"""remove put

Revision ID: 9624a0b8c726
Revises: 2fa4b10d19bb
Create Date: 2026-12-16 11:55:06.058337

"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9624a0b8c726'
down_revision: Union[str, Sequence[str], None] = '2fa4b10d19bb'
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