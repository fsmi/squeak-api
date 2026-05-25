"""Initial database schema

Revision ID: a6c381e96e4e
Revises: 
Create Date: 2026-05-25 16:31:23.310334

"""
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a6c381e96e4e'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

migration_name = Path(__file__).stem

BASE_SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def upgrade() -> None:
    sql_file = BASE_SQL_DIR / migration_name / "up.sql"

    print(f"Opening sql file '{sql_file}'")
    with open(sql_file, encoding="utf-8") as f:
        print(f"Upgrading")
        op.execute(f.read())


def downgrade() -> None:
    sql_file = BASE_SQL_DIR / migration_name / "down.sql"

    print(f"Opening sql file '{sql_file}'")
    with open(sql_file, encoding="utf-8") as f:
        print(f"Downgrading")
        op.execute(f.read())