"""add article model summary

Revision ID: 8c2f4d1a9b7e
Revises: 587538cc059f
Create Date: 2026-10-03

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "8c2f4d1a9b7e"
down_revision: Union[str, Sequence[str], None] = "587538cc059f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing articles get an empty summary; the app then shows their key points instead.
    op.add_column("article", sa.Column("model_summary", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("article") as batch_op:
        batch_op.drop_column("model_summary")
