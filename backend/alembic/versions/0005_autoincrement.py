"""ids sin reutilizar (AUTOINCREMENT)

Revision ID: 0005
Revises: 0004
"""
from alembic import op


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

TABLES = [
    "engine_profiles", "works", "work_sources", "chapters", "segments", "translations",
    "translation_segments", "glossary_terms", "site_credentials", "jobs",
]


def _rebuild(autoincrement: bool) -> None:
    for table in TABLES:
        with op.batch_alter_table(
            table, recreate="always", table_kwargs={"sqlite_autoincrement": autoincrement}
        ):
            pass


def upgrade() -> None:
    _rebuild(True)


def downgrade() -> None:
    _rebuild(False)
