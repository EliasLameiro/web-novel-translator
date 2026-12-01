"""número real de capítulo

Revision ID: 0002
Revises: 0001
"""
from collections import defaultdict

from alembic import op
import sqlalchemy as sa

from app.services.numbering import insertion_index, parse_chapter_number


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('chapters', schema=None) as batch_op:
        batch_op.add_column(sa.Column('number', sa.Float(), nullable=True))

    # Asigna número real a los capítulos de la extensión y los reordena.
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, work_id, title, url FROM chapters "
            "WHERE source_id IS NULL AND url IS NOT NULL ORDER BY work_id, position, id"
        )
    ).all()
    captured_works = {row.work_id for row in rows}
    numbers = {row.id: parse_chapter_number(row.title, row.url) for row in rows}
    for chapter_id, number in numbers.items():
        if number is not None:
            bind.execute(sa.text("UPDATE chapters SET number = :n WHERE id = :id"), {"n": number, "id": chapter_id})

    for work_id in captured_works:
        chapters = bind.execute(
            sa.text("SELECT id, position FROM chapters WHERE work_id = :w ORDER BY position, id"), {"w": work_id}
        ).all()
        ordered: list[int] = []
        for chapter in chapters:
            index = insertion_index([numbers.get(i) for i in ordered], numbers.get(chapter.id))
            ordered.insert(index, chapter.id)
        current = {chapter.id: chapter.position for chapter in chapters}
        for position, chapter_id in enumerate(ordered, start=1):
            if current[chapter_id] != position:
                bind.execute(
                    sa.text("UPDATE chapters SET position = :p WHERE id = :id"), {"p": position, "id": chapter_id}
                )


def downgrade() -> None:
    with op.batch_alter_table('chapters', schema=None) as batch_op:
        batch_op.drop_column('number')
