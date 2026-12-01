"""dominio de origen de la obra

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

from app.services.library import source_host


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('works', schema=None) as batch_op:
        batch_op.add_column(sa.Column('source_host', sa.String(length=255), nullable=True))

    # Dominio de la fuente de importación o, si no hay, del primer capítulo con URL.
    bind = op.get_bind()
    for work_id in bind.execute(sa.text("SELECT id FROM works")).scalars().all():
        url = bind.execute(
            sa.text("SELECT url FROM work_sources WHERE work_id = :w ORDER BY id LIMIT 1"), {"w": work_id}
        ).scalar() or bind.execute(
            sa.text("SELECT url FROM chapters WHERE work_id = :w AND url IS NOT NULL ORDER BY position, id LIMIT 1"),
            {"w": work_id},
        ).scalar()
        if host := source_host(url):
            bind.execute(sa.text("UPDATE works SET source_host = :h WHERE id = :w"), {"h": host, "w": work_id})


def downgrade() -> None:
    with op.batch_alter_table('works', schema=None) as batch_op:
        batch_op.drop_column('source_host')
