"""information_banner

Revision ID: 8f96e7696f64
Revises: d3d63955e28c
Create Date: 2026-06-11 09:42:12.242448

"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '8f96e7696f64'
down_revision: Union[str, Sequence[str], None] = 'd3d63955e28c'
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