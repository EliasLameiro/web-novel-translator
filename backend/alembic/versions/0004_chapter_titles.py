"""títulos de capítulo traducidos y editables

Revision ID: 0004
Revises: 0003
"""
import re

from alembic import op
import sqlalchemy as sa

from app.sources.titles import clean_chapter_title, is_placeholder


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('chapters', schema=None) as batch_op:
        batch_op.add_column(sa.Column('translated_title', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('title_edited', sa.Boolean(), nullable=False, server_default=sa.false()))

    # Limpia fechas y contadores de los títulos ya importados.
    bind = op.get_bind()
    for chapter_id, title, url in bind.execute(sa.text("SELECT id, title, url FROM chapters")).all():
        cleaned = clean_chapter_title(title)
        if is_placeholder(cleaned) and url and (match := re.search(r"(\d+)/?$", url)):
            cleaned = f"Chapter {match.group(1)}"
        if cleaned and cleaned != title:
            bind.execute(sa.text("UPDATE chapters SET title = :t WHERE id = :id"), {"t": cleaned, "id": chapter_id})

    # Los capítulos ya traducidos conservan el título del modelo.
    bind.execute(
        sa.text(
            "UPDATE chapters SET translated_title = ("
            "SELECT t.title FROM translations t WHERE t.chapter_id = chapters.id AND t.status = 'done' "
            "AND t.title IS NOT NULL ORDER BY t.id DESC LIMIT 1)"
        )
    )


def downgrade() -> None:
    with op.batch_alter_table('chapters', schema=None) as batch_op:
        batch_op.drop_column('title_edited')
        batch_op.drop_column('translated_title')
