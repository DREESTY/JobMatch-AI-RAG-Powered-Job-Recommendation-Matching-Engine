"""close the tables to every database role except their owner

Some hosts, such as Supabase, can publish the tables of a database as a web API. Without a
policy, row level security denies all access there. The application owns the tables, so
nothing changes for it. SQLite has no roles.

Revision ID: 0005
Revises: 0004
"""

from alembic import op


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

TABLES = (
    'users', 'account_tokens', 'jobs', 'job_sources', 'sync_runs', 'provider_states',
    'company_boards', 'candidate_profiles', 'candidate_chunks', 'recommendations',
    'match_explanations', 'alembic_version',
)


def _switch(action: str) -> None:
    if op.get_bind().dialect.name == 'postgresql':
        for table in TABLES:
            op.execute(f'ALTER TABLE {table} {action} ROW LEVEL SECURITY')


def upgrade() -> None:
    _switch('ENABLE')


def downgrade() -> None:
    _switch('DISABLE')
