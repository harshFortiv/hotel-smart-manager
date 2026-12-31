"""Add hotel-scoped Fish Audio agent configuration.

Revision ID: 20261230_0005
Revises: 20261229_0004
"""
from alembic import op
import sqlalchemy as sa


revision = "20261230_0005"
down_revision = "20261229_0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_calls_provider_call_id", "calls", ["provider_call_id"])
    op.add_column("calls", sa.Column("fish_agent_id", sa.String(length=120), nullable=True))
    op.create_table(
        "hotel_voice_agents",
        sa.Column(
            "hotel_id",
            sa.Integer(),
            sa.ForeignKey("hotels.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("fish_agent_id", sa.String(120), nullable=False, unique=True),
        sa.Column("execution_mode", sa.String(20), nullable=False, server_default="pipeline"),
        sa.Column("inbound_phone_number", sa.String(40), nullable=True, unique=True),
        sa.Column("fish_phone_number_id", sa.String(120), nullable=True, unique=True),
        sa.Column("fish_phone_number", sa.String(40), nullable=True, unique=True),
        sa.Column("asr_model", sa.String(80), nullable=False, server_default="transcribe-2-pro"),
        sa.Column("tts_model", sa.String(80), nullable=False, server_default="s3-pro"),
        sa.Column("voice_id", sa.String(120), nullable=True),
        sa.CheckConstraint(
            "execution_mode IN ('pipeline', 'realtime')",
            name="ck_hotel_voice_agents_execution_mode",
        ),
    )


def downgrade():
    op.drop_table("hotel_voice_agents")
    op.drop_column("calls", "fish_agent_id")
    op.drop_index("ix_calls_provider_call_id", table_name="calls")
