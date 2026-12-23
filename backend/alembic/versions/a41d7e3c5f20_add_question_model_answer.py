"""add question model answer

Revision ID: a41d7e3c5f20
Revises: 8c2f4d1a9b7e
Create Date: 2026-10-03

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a41d7e3c5f20"
down_revision: Union[str, Sequence[str], None] = "8c2f4d1a9b7e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing questions get an empty model answer; the app then shows their expected answer.
    op.add_column("question", sa.Column("model_answer", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("question") as batch_op:
        batch_op.drop_column("model_answer")
