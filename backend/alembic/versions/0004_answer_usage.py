"""What each answer cost, and the prompt it was made with. Null tokens mean the
provider did not say, not that the answer was free.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-27
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("messages") as batch:
        batch.add_column(sa.Column("llm_calls", sa.Integer()))
        batch.add_column(sa.Column("prompt_tokens", sa.Integer()))
        batch.add_column(sa.Column("completion_tokens", sa.Integer()))
        batch.add_column(sa.Column("prompt_version", sa.String(12)))


def downgrade() -> None:
    with op.batch_alter_table("messages") as batch:
        batch.drop_column("prompt_version")
        batch.drop_column("completion_tokens")
        batch.drop_column("prompt_tokens")
        batch.drop_column("llm_calls")
