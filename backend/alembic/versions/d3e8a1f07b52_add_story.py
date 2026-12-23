"""add story

Revision ID: d3e8a1f07b52
Revises: c7b90e2d6a13
Create Date: 2026-10-03

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d3e8a1f07b52"
down_revision: Union[str, Sequence[str], None] = "c7b90e2d6a13"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "story",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("source_url", sa.String(), nullable=True, unique=True),
        sa.Column("headline", sa.String(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_story_category", "story", ["category"])
    op.create_index("ix_story_created_at", "story", ["created_at"])


def downgrade() -> None:
    op.drop_table("story")
