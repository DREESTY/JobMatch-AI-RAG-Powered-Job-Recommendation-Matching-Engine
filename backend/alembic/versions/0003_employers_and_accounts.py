"""employer boards, India eligibility, account emails; removes the synthetic demo jobs

Only rows with is_demo = true are deleted, together with their recommendations and
explanations. That flag was set by the demo seed alone, never by a provider or a user.
Real jobs, accounts, profiles, resumes and settings are kept.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

UTC = sa.DateTime(timezone=True)
_INDEXED = ('india_eligible', 'source_type')


def upgrade() -> None:
    _delete_demo_jobs()

    with op.batch_alter_table('jobs') as batch_op:
        batch_op.drop_index(batch_op.f('ix_jobs_is_demo'))
        batch_op.drop_column('is_demo')
        batch_op.add_column(sa.Column('cities', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('states', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('remote_scope', sa.String(10), nullable=True))
        batch_op.add_column(sa.Column('india_eligible', sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column('is_graduate_program', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('department', sa.String(200), nullable=True))
        batch_op.add_column(sa.Column('source_type', sa.String(20), nullable=True))
        batch_op.add_column(sa.Column('ats_provider', sa.String(30), nullable=True))
        batch_op.add_column(sa.Column('employer_careers_url', sa.String(2000), nullable=True))
        batch_op.add_column(sa.Column('link_status', sa.String(10), nullable=True))
        batch_op.add_column(sa.Column('link_checked_at', UTC, nullable=True))
        batch_op.add_column(sa.Column('link_failures', sa.Integer(), nullable=False, server_default='0'))
        batch_op.add_column(sa.Column('rules_version', sa.Integer(), nullable=False, server_default='0'))
        for name in _INDEXED:
            batch_op.create_index(batch_op.f(f'ix_jobs_{name}'), [name], unique=False)
    # Every provider before this version was an aggregator. Jobs without a listing were
    # added by a user and have no source type.
    op.execute(
        "UPDATE jobs SET source_type = 'JOB_AGGREGATOR' "
        "WHERE EXISTS (SELECT 1 FROM job_sources WHERE job_sources.job_id = jobs.id)"
    )

    with op.batch_alter_table('job_sources') as batch_op:
        batch_op.add_column(sa.Column('source_type', sa.String(20), nullable=False, server_default='JOB_AGGREGATOR'))
        batch_op.add_column(sa.Column('board', sa.String(100), nullable=True))
        batch_op.add_column(sa.Column('careers_url', sa.String(2000), nullable=True))
        batch_op.create_index(batch_op.f('ix_job_sources_board'), ['board'], unique=False)

    with op.batch_alter_table('recommendations') as batch_op:
        batch_op.add_column(sa.Column('rank_score', sa.Float(), nullable=False, server_default='0'))
    op.execute('UPDATE recommendations SET rank_score = score')

    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('email_verified_at', UTC, nullable=True))
    with op.batch_alter_table('candidate_profiles') as batch_op:
        batch_op.add_column(sa.Column('preferred_job_types', sa.JSON(), nullable=False, server_default='[]'))
        batch_op.add_column(sa.Column('strict_experience', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('extraction_confidence', sa.JSON(), nullable=False, server_default='{}'))
    _drop_defaults()

    op.create_table('company_boards',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('company', sa.String(200), nullable=False),
        sa.Column('careers_url', sa.String(2000), nullable=False),
        sa.Column('ats', sa.String(30), nullable=True),
        sa.Column('identifier', sa.String(100), nullable=True),
        sa.Column('sector', sa.String(60), nullable=False),
        sa.Column('note', sa.String(300), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('error', sa.String(300), nullable=True),
        sa.Column('published_jobs', sa.Integer(), nullable=False),
        sa.Column('relevant_jobs', sa.Integer(), nullable=False),
        sa.Column('verified_at', UTC, nullable=True),
        sa.Column('last_checked_at', UTC, nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ats', 'identifier'),
        sa.UniqueConstraint('company'),
    )
    op.create_table('account_tokens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('purpose', sa.String(20), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False),
        sa.Column('email', sa.String(254), nullable=False),
        sa.Column('created_at', UTC, nullable=False),
        sa.Column('expires_at', UTC, nullable=False),
        sa.Column('used_at', UTC, nullable=True),
        sa.Column('revoked_at', UTC, nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index(op.f('ix_account_tokens_user_id'), 'account_tokens', ['user_id'])


def _delete_demo_jobs() -> None:
    connection = op.get_bind()
    real = "SELECT COUNT(*) FROM jobs WHERE NOT is_demo"
    before = connection.scalar(sa.text(real))
    demo = "SELECT id FROM jobs WHERE is_demo"
    # SQLite has foreign keys switched off during migrations, so nothing cascades.
    for table in ('recommendations', 'match_explanations', 'job_sources'):
        op.execute(f"DELETE FROM {table} WHERE job_id IN ({demo})")
    op.execute("DELETE FROM jobs WHERE is_demo")
    if connection.scalar(sa.text("SELECT COUNT(*) FROM jobs")) != before:
        raise RuntimeError("The number of real jobs changed; the migration is undone.")


def _drop_defaults() -> None:
    boolean, integer = sa.Boolean(), sa.Integer()
    with op.batch_alter_table('jobs') as batch_op:
        batch_op.alter_column('is_graduate_program', server_default=None, existing_type=boolean)
        batch_op.alter_column('link_failures', server_default=None, existing_type=integer)
        batch_op.alter_column('rules_version', server_default=None, existing_type=integer)
    with op.batch_alter_table('job_sources') as batch_op:
        batch_op.alter_column('source_type', server_default=None, existing_type=sa.String(20))
    with op.batch_alter_table('recommendations') as batch_op:
        batch_op.alter_column('rank_score', server_default=None, existing_type=sa.Float())
    with op.batch_alter_table('candidate_profiles') as batch_op:
        batch_op.alter_column('preferred_job_types', server_default=None, existing_type=sa.JSON())
        batch_op.alter_column('strict_experience', server_default=None, existing_type=boolean)
        batch_op.alter_column('extraction_confidence', server_default=None, existing_type=sa.JSON())


def downgrade() -> None:
    """Restores the schema. Deleted demo jobs do not come back."""
    op.drop_table('account_tokens')
    op.drop_table('company_boards')
    # Version 0002 knows neither the level "junior" nor employer listings by board.
    for table in ('jobs', 'candidate_profiles'):
        op.execute(f"UPDATE {table} SET experience_level = 'entry' WHERE experience_level = 'junior'")
    with op.batch_alter_table('candidate_profiles') as batch_op:
        for name in ('preferred_job_types', 'strict_experience', 'extraction_confidence'):
            batch_op.drop_column(name)
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('email_verified_at')
    with op.batch_alter_table('recommendations') as batch_op:
        batch_op.drop_column('rank_score')
    with op.batch_alter_table('job_sources') as batch_op:
        batch_op.drop_index(batch_op.f('ix_job_sources_board'))
        for name in ('source_type', 'board', 'careers_url'):
            batch_op.drop_column(name)
    with op.batch_alter_table('jobs') as batch_op:
        for name in _INDEXED:
            batch_op.drop_index(batch_op.f(f'ix_jobs_{name}'))
        for name in (
            'cities', 'states', 'remote_scope', 'india_eligible', 'is_graduate_program',
            'department', 'source_type', 'ats_provider', 'employer_careers_url', 'link_status',
            'link_checked_at', 'link_failures', 'rules_version',
        ):
            batch_op.drop_column(name)
        batch_op.add_column(sa.Column('is_demo', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.create_index(batch_op.f('ix_jobs_is_demo'), ['is_demo'], unique=False)
    with op.batch_alter_table('jobs') as batch_op:
        batch_op.alter_column('is_demo', server_default=None, existing_type=sa.Boolean())
