"""update artifacts and staged rollouts

Revision ID: 43c90d611137
Revises: d114459a1a97
Create Date: 2026-12-23 18:16:13.134887

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '43c90d611137'
down_revision: Union[str, Sequence[str], None] = 'd114459a1a97'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


artifact_state = postgresql.ENUM(
    'uploading', 'verifying', 'ready', 'rejected', name='artifact_state', create_type=False
)


def upgrade() -> None:
    """Upgrade schema."""
    for value in ('paused', 'halted', 'cancelled'):
        op.execute(f"ALTER TYPE rollout_status ADD VALUE IF NOT EXISTS '{value}'")
    for value in ('skipped', 'cancelled'):
        op.execute(f"ALTER TYPE device_rollout_status ADD VALUE IF NOT EXISTS '{value}'")
    artifact_state.create(op.get_bind(), checkfirst=True)
    op.add_column('device', sa.Column('fleet_group', sa.String(), nullable=True))
    op.create_index(op.f('ix_device_fleet_group'), 'device', ['fleet_group'], unique=False)
    op.add_column('update_artifact', sa.Column('size_bytes', sa.BigInteger(), server_default='0', nullable=False))
    op.add_column('update_artifact', sa.Column('filename', sa.String(), server_default='', nullable=False))
    op.add_column('update_artifact', sa.Column('state', artifact_state, server_default='uploading', nullable=False))
    op.add_column('update_artifact', sa.Column('error', sa.String(), nullable=True))
    op.add_column('update_artifact', sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('update_artifact', sa.Column('created_by', sa.UUID(), nullable=True))
    op.drop_constraint(op.f('uq_artifact_tenant_version'), 'update_artifact', type_='unique')
    op.create_index(op.f('ix_update_artifact_state'), 'update_artifact', ['state'], unique=False)
    op.create_unique_constraint('uq_artifact_tenant_version_board', 'update_artifact', ['tenant_id', 'version', 'target_board_rev'])
    op.create_foreign_key('update_artifact_created_by_fkey', 'update_artifact', 'user', ['created_by'], ['id'], ondelete='SET NULL')
    op.add_column('update_rollout', sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.add_column('update_rollout', sa.Column('created_by', sa.UUID(), nullable=True))
    op.add_column('update_rollout', sa.Column('stages', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False))
    op.add_column('update_rollout', sa.Column('current_stage', sa.Integer(), server_default='0', nullable=False))
    op.add_column('update_rollout', sa.Column('max_failures', sa.Integer(), server_default='1', nullable=False))
    op.add_column('update_rollout', sa.Column('accepted_failures', sa.Integer(), server_default='0', nullable=False))
    op.add_column('update_rollout', sa.Column('device_timeout_min', sa.Integer(), server_default='120', nullable=False))
    op.add_column('update_rollout', sa.Column('offline_timeout_h', sa.Integer(), server_default='168', nullable=False))
    op.add_column('update_rollout', sa.Column('halt_reason', sa.String(), nullable=True))
    op.create_foreign_key('update_rollout_created_by_fkey', 'update_rollout', 'user', ['created_by'], ['id'], ondelete='SET NULL')
    op.add_column('update_rollout_device', sa.Column('stage', sa.Integer(), server_default='0', nullable=False))
    op.add_column('update_rollout_device', sa.Column('command_id', sa.String(), nullable=True))
    op.add_column('update_rollout_device', sa.Column('dispatched_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('update_rollout_device', 'dispatched_at')
    op.drop_column('update_rollout_device', 'command_id')
    op.drop_column('update_rollout_device', 'stage')
    op.drop_constraint('update_rollout_created_by_fkey', 'update_rollout', type_='foreignkey')
    op.drop_column('update_rollout', 'halt_reason')
    op.drop_column('update_rollout', 'offline_timeout_h')
    op.drop_column('update_rollout', 'device_timeout_min')
    op.drop_column('update_rollout', 'accepted_failures')
    op.drop_column('update_rollout', 'max_failures')
    op.drop_column('update_rollout', 'current_stage')
    op.drop_column('update_rollout', 'stages')
    op.drop_column('update_rollout', 'created_by')
    op.drop_column('update_rollout', 'created_at')
    op.drop_constraint('update_artifact_created_by_fkey', 'update_artifact', type_='foreignkey')
    op.drop_constraint('uq_artifact_tenant_version_board', 'update_artifact', type_='unique')
    op.drop_index(op.f('ix_update_artifact_state'), table_name='update_artifact')
    op.create_unique_constraint(op.f('uq_artifact_tenant_version'), 'update_artifact', ['tenant_id', 'version'])
    op.drop_column('update_artifact', 'created_by')
    op.drop_column('update_artifact', 'verified_at')
    op.drop_column('update_artifact', 'error')
    op.drop_column('update_artifact', 'state')
    op.drop_column('update_artifact', 'filename')
    op.drop_column('update_artifact', 'size_bytes')
    op.drop_index(op.f('ix_device_fleet_group'), table_name='device')
    op.drop_column('device', 'fleet_group')
    artifact_state.drop(op.get_bind(), checkfirst=True)
    # Postgres cannot remove an enum value, so the types are rebuilt.
    _shrink_enum(
        'update_rollout', 'rollout_status', ('pending', 'in_progress', 'completed', 'failed')
    )
    _shrink_enum(
        'update_rollout_device',
        'device_rollout_status',
        ('pending', 'applying', 'succeeded', 'failed'),
    )


def _shrink_enum(table: str, name: str, values: tuple[str, ...]) -> None:
    """Rebuild an enum with only `values`; rows with any other become 'failed'."""
    listed = ", ".join(f"'{v}'" for v in values)
    op.execute(f"ALTER TYPE {name} RENAME TO {name}_old")
    op.execute(f"CREATE TYPE {name} AS ENUM ({listed})")
    op.execute(
        f"ALTER TABLE {table} ALTER COLUMN status TYPE {name} USING "
        f"(CASE WHEN status::text IN ({listed}) THEN status::text ELSE 'failed' END)::{name}"
    )
    op.execute(f"DROP TYPE {name}_old")
