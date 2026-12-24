"""device link: durable frames, commands, config push

Revision ID: d114459a1a97
Revises: c1a2b3c4d5e6
Create Date: 2026-12-23 18:05:10.610691

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'd114459a1a97'
down_revision: Union[str, Sequence[str], None] = 'c1a2b3c4d5e6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('config_push',
    sa.Column('device_id', sa.UUID(), nullable=False),
    sa.Column('revision', sa.BigInteger(), nullable=False),
    sa.Column('payload', sa.LargeBinary(), nullable=False),
    sa.Column('signature', sa.LargeBinary(), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('status', sa.Enum('pending', 'sent', 'applied', 'partial', 'rejected', 'rolled_back', 'superseded', name='config_push_status'), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('last_sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('sent_connection_id', sa.UUID(), nullable=True),
    sa.Column('reported_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('error', sa.String(), nullable=True),
    sa.Column('kept_local_paths', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['user.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['device_id'], ['device.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('device_id', 'revision', name='uq_config_push_device_revision')
    )
    op.create_index(op.f('ix_config_push_device_id'), 'config_push', ['device_id'], unique=False)
    op.create_index(op.f('ix_config_push_status'), 'config_push', ['status'], unique=False)
    op.create_table('device_config_report',
    sa.Column('revision', sa.BigInteger(), nullable=False),
    sa.Column('result', sa.String(), nullable=False),
    sa.Column('error', sa.String(), nullable=False),
    sa.Column('kept_local_paths', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('device_id', sa.UUID(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['device.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_device_config_report_device_id'), 'device_config_report', ['device_id'], unique=False)
    op.create_table('device_event',
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('actor', sa.String(), nullable=False),
    sa.Column('detail', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('device_id', sa.UUID(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['device.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_device_event_device_at', 'device_event', ['device_id', 'at'], unique=False)
    op.create_index(op.f('ix_device_event_device_id'), 'device_event', ['device_id'], unique=False)
    op.create_index(op.f('ix_device_event_kind'), 'device_event', ['kind'], unique=False)
    op.create_table('device_frame_receipt',
    sa.Column('device_id', sa.UUID(), nullable=False),
    sa.Column('spool_epoch', sa.String(length=64), nullable=False),
    sa.Column('seq', sa.BigInteger(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('reject_reason', sa.String(), nullable=True),
    sa.Column('raw_frame', sa.LargeBinary(), nullable=True),
    sa.ForeignKeyConstraint(['device_id'], ['device.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('device_id', 'spool_epoch', 'seq')
    )
    op.create_table('device_health',
    sa.Column('score', sa.Float(), nullable=False),
    sa.Column('factors', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('degraded_units', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('device_id', sa.UUID(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['device.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_device_health_device_at', 'device_health', ['device_id', 'at'], unique=False)
    op.create_index(op.f('ix_device_health_device_id'), 'device_health', ['device_id'], unique=False)
    op.create_table('device_update_progress',
    sa.Column('rollout_id', sa.String(), nullable=False),
    sa.Column('artifact_id', sa.String(), nullable=False),
    sa.Column('phase', sa.String(), nullable=False),
    sa.Column('percent', sa.Integer(), nullable=False),
    sa.Column('detail', sa.String(), nullable=False),
    sa.Column('running_version', sa.String(), nullable=False),
    sa.Column('device_id', sa.UUID(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['device.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_device_update_progress_device_id'), 'device_update_progress', ['device_id'], unique=False)
    op.create_index(op.f('ix_device_update_progress_rollout_id'), 'device_update_progress', ['rollout_id'], unique=False)
    op.create_table('reported_alarm',
    sa.Column('alarm_id', sa.BigInteger(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('owner', sa.String(), nullable=False),
    sa.Column('severity', sa.String(), nullable=False),
    sa.Column('text', sa.String(), nullable=False),
    sa.Column('state', postgresql.ENUM(name='alarm_state', create_type=False), nullable=False),
    sa.Column('triggered_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('device_id', sa.UUID(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['device.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_reported_alarm_device_alarm', 'reported_alarm', ['device_id', 'alarm_id'], unique=False)
    op.create_index(op.f('ix_reported_alarm_device_id'), 'reported_alarm', ['device_id'], unique=False)
    op.create_index(op.f('ix_reported_alarm_state'), 'reported_alarm', ['state'], unique=False)
    op.add_column('backup', sa.Column('request_ref', sa.String(), nullable=True))
    op.add_column('backup', sa.Column('command_id', sa.String(), nullable=True))
    op.add_column('backup', sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True))
    op.alter_column('backup', 'size_bytes',
               existing_type=sa.INTEGER(),
               type_=sa.BigInteger(),
               existing_nullable=False)
    op.create_index(op.f('ix_backup_command_id'), 'backup', ['command_id'], unique=False)
    op.create_unique_constraint('uq_backup_device_request_ref', 'backup', ['device_id', 'request_ref'])
    op.add_column('device', sa.Column('board', sa.String(), nullable=True))
    op.add_column('device', sa.Column('hostname', sa.String(), nullable=True))
    op.add_column('device', sa.Column('os_version', sa.String(), nullable=True))
    op.add_column('device', sa.Column('suite_version', sa.String(), nullable=True))
    op.add_column('device', sa.Column('agent_version', sa.String(), nullable=True))
    op.add_column('device', sa.Column('config_revision', sa.BigInteger(), server_default='0', nullable=False))
    op.add_column('device', sa.Column('boot_id', sa.String(), nullable=True))
    op.add_column('device', sa.Column('boot_count', sa.BigInteger(), nullable=True))
    op.add_column('device', sa.Column('identity_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('device', sa.Column('health_score', sa.Float(), nullable=True))
    op.add_column('device', sa.Column('health_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('device', sa.Column('connection_id', sa.UUID(), nullable=True))
    op.add_column('log_bundle', sa.Column('request_ref', sa.String(), nullable=True))
    op.add_column('log_bundle', sa.Column('command_id', sa.String(), nullable=True))
    op.alter_column('log_bundle', 'size_bytes',
               existing_type=sa.INTEGER(),
               type_=sa.BigInteger(),
               existing_nullable=False)
    op.create_index(op.f('ix_log_bundle_command_id'), 'log_bundle', ['command_id'], unique=False)
    op.create_unique_constraint('uq_log_bundle_device_request_ref', 'log_bundle', ['device_id', 'request_ref'])
    # Rows queued before this revision were never delivered. Expire them, so an
    # old restore or factory reset does not run when the gateway is upgraded.
    command_status = sa.Enum('pending', 'sent', 'succeeded', 'failed', 'expired', 'cancelled', name='command_status')
    command_status.create(op.get_bind(), checkfirst=True)
    op.add_column('pending_command', sa.Column('status', command_status, server_default='expired', nullable=False))
    op.alter_column('pending_command', 'status', server_default=None)
    op.add_column('pending_command', sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('pending_command', sa.Column('attempts', sa.Integer(), server_default='0', nullable=False))
    op.alter_column('pending_command', 'attempts', server_default=None)
    op.add_column('pending_command', sa.Column('last_sent_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('pending_command', sa.Column('sent_connection_id', sa.UUID(), nullable=True))
    op.add_column('pending_command', sa.Column('acked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('pending_command', sa.Column('error', sa.String(), nullable=True))
    op.create_index(op.f('ix_pending_command_status'), 'pending_command', ['status'], unique=False)
    op.add_column('update_rollout_device', sa.Column('phase', sa.String(), nullable=True))
    op.add_column('update_rollout_device', sa.Column('percent', sa.Integer(), nullable=True))
    op.add_column('update_rollout_device', sa.Column('detail', sa.String(), nullable=True))
    op.add_column('update_rollout_device', sa.Column('running_version', sa.String(), nullable=True))
    op.add_column('update_rollout_device', sa.Column('progress_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('update_rollout_device', 'progress_at')
    op.drop_column('update_rollout_device', 'running_version')
    op.drop_column('update_rollout_device', 'detail')
    op.drop_column('update_rollout_device', 'percent')
    op.drop_column('update_rollout_device', 'phase')
    op.drop_index(op.f('ix_pending_command_status'), table_name='pending_command')
    op.drop_column('pending_command', 'error')
    op.drop_column('pending_command', 'acked_at')
    op.drop_column('pending_command', 'sent_connection_id')
    op.drop_column('pending_command', 'last_sent_at')
    op.drop_column('pending_command', 'attempts')
    op.drop_column('pending_command', 'expires_at')
    op.drop_column('pending_command', 'status')
    op.drop_constraint('uq_log_bundle_device_request_ref', 'log_bundle', type_='unique')
    op.drop_index(op.f('ix_log_bundle_command_id'), table_name='log_bundle')
    op.alter_column('log_bundle', 'size_bytes',
               existing_type=sa.BigInteger(),
               type_=sa.INTEGER(),
               existing_nullable=False)
    op.drop_column('log_bundle', 'command_id')
    op.drop_column('log_bundle', 'request_ref')
    op.drop_column('device', 'connection_id')
    op.drop_column('device', 'health_at')
    op.drop_column('device', 'health_score')
    op.drop_column('device', 'identity_at')
    op.drop_column('device', 'boot_count')
    op.drop_column('device', 'boot_id')
    op.drop_column('device', 'config_revision')
    op.drop_column('device', 'agent_version')
    op.drop_column('device', 'suite_version')
    op.drop_column('device', 'os_version')
    op.drop_column('device', 'hostname')
    op.drop_column('device', 'board')
    op.drop_constraint('uq_backup_device_request_ref', 'backup', type_='unique')
    op.drop_index(op.f('ix_backup_command_id'), table_name='backup')
    op.alter_column('backup', 'size_bytes',
               existing_type=sa.BigInteger(),
               type_=sa.INTEGER(),
               existing_nullable=False)
    op.drop_column('backup', 'completed_at')
    op.drop_column('backup', 'command_id')
    op.drop_column('backup', 'request_ref')
    op.drop_index(op.f('ix_reported_alarm_state'), table_name='reported_alarm')
    op.drop_index(op.f('ix_reported_alarm_device_id'), table_name='reported_alarm')
    op.drop_index('ix_reported_alarm_device_alarm', table_name='reported_alarm')
    op.drop_table('reported_alarm')
    op.drop_index(op.f('ix_device_update_progress_rollout_id'), table_name='device_update_progress')
    op.drop_index(op.f('ix_device_update_progress_device_id'), table_name='device_update_progress')
    op.drop_table('device_update_progress')
    op.drop_index(op.f('ix_device_health_device_id'), table_name='device_health')
    op.drop_index('ix_device_health_device_at', table_name='device_health')
    op.drop_table('device_health')
    op.drop_table('device_frame_receipt')
    op.drop_index(op.f('ix_device_event_kind'), table_name='device_event')
    op.drop_index(op.f('ix_device_event_device_id'), table_name='device_event')
    op.drop_index('ix_device_event_device_at', table_name='device_event')
    op.drop_table('device_event')
    op.drop_index(op.f('ix_device_config_report_device_id'), table_name='device_config_report')
    op.drop_table('device_config_report')
    op.drop_index(op.f('ix_config_push_status'), table_name='config_push')
    op.drop_index(op.f('ix_config_push_device_id'), table_name='config_push')
    op.drop_table('config_push')
    sa.Enum(name='command_status').drop(op.get_bind(), checkfirst=True)
    sa.Enum(name='config_push_status').drop(op.get_bind(), checkfirst=True)
