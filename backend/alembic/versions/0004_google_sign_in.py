"""sign-in with Google: the subject of the Google account, and accounts without a password

Existing accounts are not changed.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('google_sub', sa.String(255), nullable=True))
        batch_op.alter_column('password_hash', existing_type=sa.String(255), nullable=True)
        batch_op.create_unique_constraint(batch_op.f('uq_users_google_sub'), ['google_sub'])


def downgrade() -> None:
    """Accounts without a password stay, and can be recovered with a password reset."""
    op.execute("UPDATE users SET password_hash = '!' WHERE password_hash IS NULL")
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_constraint(batch_op.f('uq_users_google_sub'), type_='unique')
        batch_op.alter_column('password_hash', existing_type=sa.String(255), nullable=False)
        batch_op.drop_column('google_sub')
