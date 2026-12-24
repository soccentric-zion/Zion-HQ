"""retention indexes

Revision ID: 3b351c067d84
Revises: 43c90d611137
Create Date: 2026-12-24 04:14:45.232306

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3b351c067d84'
down_revision: Union[str, Sequence[str], None] = '43c90d611137'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index(op.f('ix_device_config_report_received_at'), 'device_config_report', ['received_at'], unique=False)
    op.create_index(op.f('ix_device_event_received_at'), 'device_event', ['received_at'], unique=False)
    op.create_index('ix_device_frame_receipt_rejected_at', 'device_frame_receipt', ['received_at'], unique=False, postgresql_where=sa.text('reject_reason IS NOT NULL'))
    op.create_index(op.f('ix_device_health_received_at'), 'device_health', ['received_at'], unique=False)
    op.create_index(op.f('ix_device_update_progress_received_at'), 'device_update_progress', ['received_at'], unique=False)
    op.create_index(op.f('ix_reported_alarm_received_at'), 'reported_alarm', ['received_at'], unique=False)    # Nothing ever evaluated these, and the API no longer accepts them. Kept,
    # but shown as disabled.
    op.execute(
        "UPDATE alarm_rule SET enabled = false WHERE condition->>'kind' = 'telemetry_threshold'"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_reported_alarm_received_at'), table_name='reported_alarm')
    op.drop_index(op.f('ix_device_update_progress_received_at'), table_name='device_update_progress')
    op.drop_index(op.f('ix_device_health_received_at'), table_name='device_health')
    op.drop_index('ix_device_frame_receipt_rejected_at', table_name='device_frame_receipt', postgresql_where=sa.text('reject_reason IS NOT NULL'))
    op.drop_index(op.f('ix_device_event_received_at'), table_name='device_event')
    op.drop_index(op.f('ix_device_config_report_received_at'), table_name='device_config_report')
