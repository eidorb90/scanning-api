"""Added video information columns to video

Revision ID: a93bdc5f5573
Revises: 
Create Date: 2026-12-04 17:12:47.089360

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a93bdc5f5573'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('video', sa.Column('dog_name', sa.String(length=30), nullable=True))
    op.add_column('video', sa.Column('breed', sa.String(length=50), nullable=True))
    op.add_column('video', sa.Column('body_part', sa.String(length=50), nullable=True))
    op.add_column('video', sa.Column('weight', sa.Integer(), nullable=True))
    op.add_column('video', sa.Column('age', sa.Integer(), nullable=True))
    op.add_column('video', sa.Column('condition', sa.String(500), nullable=True))
    op.add_column('video', sa.Column('activity_level', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('video', 'activity_level')
    op.drop_column('video', 'condition')
    op.drop_column('video', 'age')
    op.drop_column('video', 'weight')
    op.drop_column('video', 'body_part')
    op.drop_column('video', 'breed')
    op.drop_column('video', 'dog_name')