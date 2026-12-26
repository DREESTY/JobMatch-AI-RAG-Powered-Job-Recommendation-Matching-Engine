"""real job discovery: provider listings, freshness and synchronisation log

Existing jobs, recommendations and accounts are kept.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

UTC = sa.DateTime(timezone=True)
_INDEXED = ('remote_status', 'source_name', 'source_published_at', 'is_active', 'is_demo', 'dedupe_key')


def upgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('is_admin', sa.Boolean(), nullable=False, server_default=sa.false()))

    with op.batch_alter_table('jobs') as batch_op:
        batch_op.alter_column('is_synthetic', new_column_name='is_demo', existing_type=sa.Boolean())
        batch_op.alter_column('source', new_column_name='source_name', existing_type=sa.String(40))
        batch_op.alter_column('created_at', new_column_name='first_seen_at', existing_type=UTC)
        batch_op.alter_column('source_url', type_=sa.String(2000), existing_type=sa.String(1000))
        batch_op.alter_column('location', nullable=True, existing_type=sa.String(200))
        batch_op.alter_column('experience_level', nullable=True, existing_type=sa.String(20))
        batch_op.alter_column('employment_type', nullable=True, existing_type=sa.String(20))
        batch_op.add_column(sa.Column('country', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('remote_status', sa.String(10), nullable=True))
        batch_op.add_column(sa.Column('salary_min', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('salary_max', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('salary_currency', sa.String(3), nullable=True))
        batch_op.add_column(sa.Column('salary_period', sa.String(10), nullable=True))
        batch_op.add_column(sa.Column('salary_text', sa.String(200), nullable=True))
        batch_op.add_column(sa.Column('description_is_excerpt', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('external_job_id', sa.String(255), nullable=True))
        batch_op.add_column(sa.Column('original_application_url', sa.String(2000), nullable=True))
        batch_op.add_column(sa.Column('source_published_at', UTC, nullable=True))
        batch_op.add_column(sa.Column('source_date_is_update', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('expires_at', UTC, nullable=True))
        batch_op.add_column(sa.Column('last_seen_at', UTC, nullable=True))
        batch_op.add_column(sa.Column('last_verified_at', UTC, nullable=True))
        batch_op.add_column(sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column('inactive_reason', sa.String(20), nullable=True))
        batch_op.add_column(sa.Column('inactive_since', UTC, nullable=True))
        batch_op.add_column(sa.Column('dedupe_key', sa.String(64), nullable=True))

    jobs = sa.table(
        'jobs',
        sa.column('is_remote', sa.Boolean), sa.column('remote_status', sa.String),
        sa.column('source_url', sa.String), sa.column('original_application_url', sa.String),
        sa.column('first_seen_at', UTC), sa.column('last_seen_at', UTC),
        sa.column('location', sa.String), sa.column('country', sa.Text),
    )
    # is_remote = false never meant "on site", so only the positive value is carried over.
    op.execute(jobs.update().where(jobs.c.is_remote.is_(True)).values(remote_status='remote'))
    op.execute(jobs.update().values(
        original_application_url=jobs.c.source_url, last_seen_at=jobs.c.first_seen_at,
    ))
    # Placeholder that earlier versions stored for a missing location.
    op.execute(jobs.update().where(jobs.c.location == 'Not specified').values(location=None))
    _fill_countries(jobs)

    with op.batch_alter_table('jobs') as batch_op:
        batch_op.drop_column('is_remote')
        batch_op.alter_column('last_seen_at', nullable=False, existing_type=UTC)
        for name in ('description_is_excerpt', 'source_date_is_update', 'is_active'):
            batch_op.alter_column(name, server_default=None, existing_type=sa.Boolean())
        for name in _INDEXED:
            batch_op.create_index(batch_op.f(f'ix_jobs_{name}'), [name], unique=False)
    with op.batch_alter_table('users') as batch_op:
        batch_op.alter_column('is_admin', server_default=None, existing_type=sa.Boolean())

    op.create_table('job_sources',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('job_id', sa.Integer(), nullable=False),
        sa.Column('provider', sa.String(30), nullable=False),
        sa.Column('external_id', sa.String(255), nullable=False),
        sa.Column('source_name', sa.String(40), nullable=False),
        sa.Column('source_url', sa.String(2000), nullable=False),
        sa.Column('application_url', sa.String(2000), nullable=False),
        sa.Column('canonical_url', sa.String(2000), nullable=False),
        sa.Column('published_at', UTC, nullable=True),
        sa.Column('date_is_update', sa.Boolean(), nullable=False),
        sa.Column('expires_at', UTC, nullable=True),
        sa.Column('payload_hash', sa.String(64), nullable=False),
        sa.Column('first_seen_at', UTC, nullable=False),
        sa.Column('last_seen_at', UTC, nullable=False),
        sa.Column('last_verified_at', UTC, nullable=False),
        sa.Column('last_checked_at', UTC, nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('inactive_reason', sa.String(20), nullable=True),
        sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider', 'external_id'),
    )
    op.create_index(op.f('ix_job_sources_job_id'), 'job_sources', ['job_id'])
    op.create_index(op.f('ix_job_sources_canonical_url'), 'job_sources', ['canonical_url'])

    op.create_table('provider_states',
        sa.Column('provider', sa.String(30), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('locked_at', UTC, nullable=True),
        sa.Column('last_attempt_at', UTC, nullable=True),
        sa.Column('last_success_at', UTC, nullable=True),
        sa.Column('consecutive_failures', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('provider'),
    )
    op.create_table('sync_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('provider', sa.String(30), nullable=False),
        sa.Column('trigger', sa.String(10), nullable=False),
        sa.Column('query', sa.String(200), nullable=True),
        sa.Column('status', sa.String(10), nullable=False),
        sa.Column('started_at', UTC, nullable=False),
        sa.Column('finished_at', UTC, nullable=True),
        *(sa.Column(name, sa.Integer(), nullable=False) for name in (
            'requests', 'fetched', 'created', 'updated', 'unchanged', 'duplicates', 'invalid',
            'deactivated',
        )),
        sa.Column('error_kind', sa.String(20), nullable=True),
        sa.Column('error', sa.String(500), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_sync_runs_provider'), 'sync_runs', ['provider'])
    op.create_index(op.f('ix_sync_runs_started_at'), 'sync_runs', ['started_at'])


def _fill_countries(jobs) -> None:
    """Derive the country of existing jobs from their location text."""
    from app.utils.places import normalise_location

    connection = op.get_bind()
    locations = connection.execute(sa.select(jobs.c.location).distinct()).scalars().all()
    for text in locations:
        countries = normalise_location(text).countries
        if countries:
            connection.execute(
                jobs.update().where(jobs.c.location == text).values(country=', '.join(countries))
            )


def downgrade() -> None:
    op.drop_table('sync_runs')
    op.drop_table('provider_states')
    op.drop_table('job_sources')

    jobs = sa.table(
        'jobs',
        sa.column('is_remote', sa.Boolean), sa.column('remote_status', sa.String),
        sa.column('location', sa.String), sa.column('experience_level', sa.String),
        sa.column('employment_type', sa.String), sa.column('source_url', sa.String),
    )
    with op.batch_alter_table('jobs') as batch_op:
        batch_op.add_column(sa.Column('is_remote', sa.Boolean(), nullable=False, server_default=sa.false()))
        for name in _INDEXED:
            batch_op.drop_index(batch_op.f(f'ix_jobs_{name}'))
    op.execute(jobs.update().where(jobs.c.remote_status == 'remote').values(is_remote=True))
    # The old schema has no way to say "unknown".
    op.execute(jobs.update().where(jobs.c.location.is_(None)).values(location='Not specified'))
    op.execute(jobs.update().where(jobs.c.experience_level.is_(None)).values(experience_level='mid'))
    op.execute(jobs.update().where(jobs.c.employment_type.is_(None)).values(employment_type='full_time'))
    op.execute(jobs.update().where(sa.func.length(jobs.c.source_url) > 1000).values(source_url=None))
    with op.batch_alter_table('jobs') as batch_op:
        batch_op.alter_column('is_remote', server_default=None, existing_type=sa.Boolean())
        for name in (
            'country', 'remote_status', 'salary_min', 'salary_max', 'salary_currency',
            'salary_period', 'salary_text', 'description_is_excerpt', 'external_job_id',
            'original_application_url', 'source_published_at', 'source_date_is_update',
            'expires_at', 'last_seen_at', 'last_verified_at', 'is_active', 'inactive_reason',
            'inactive_since', 'dedupe_key',
        ):
            batch_op.drop_column(name)
        batch_op.alter_column('employment_type', nullable=False, existing_type=sa.String(20))
        batch_op.alter_column('experience_level', nullable=False, existing_type=sa.String(20))
        batch_op.alter_column('location', nullable=False, existing_type=sa.String(200))
        batch_op.alter_column('source_url', type_=sa.String(1000), existing_type=sa.String(2000))
        batch_op.alter_column('first_seen_at', new_column_name='created_at', existing_type=UTC)
        batch_op.alter_column('source_name', new_column_name='source', existing_type=sa.String(40))
        batch_op.alter_column('is_demo', new_column_name='is_synthetic', existing_type=sa.Boolean())

    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('is_admin')
