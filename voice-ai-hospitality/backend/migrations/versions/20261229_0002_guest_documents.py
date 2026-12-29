"""Add staff authentication and guest document management.

Revision ID: 20261229_0002
Revises: 20261229_0001
"""
from alembic import op
import sqlalchemy as sa

revision = "20261229_0002"
down_revision = "20261229_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "staff_users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(120), nullable=False),
        sa.Column("password_hash", sa.String(256), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("hotel_id", sa.Integer(), sa.ForeignKey("hotels.id"), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "role IN ('super_admin', 'hotel_admin', 'receptionist', 'document_reviewer')",
            name="ck_staff_users_role",
        ),
    )
    op.create_index("ix_staff_users_hotel_id", "staff_users", ["hotel_id"])
    op.create_index("ix_staff_users_username", "staff_users", ["username"], unique=True)
    op.create_table(
        "guest_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("hotel_id", sa.Integer(), sa.ForeignKey("hotels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("guest_id", sa.Integer(), sa.ForeignKey("guests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reservation_id", sa.Integer(), sa.ForeignKey("reservations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("document_type", sa.String(40), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(180), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(80), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("document_number_encrypted", sa.Text(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("verification_status", sa.String(20), nullable=False),
        sa.Column("verification_notes", sa.Text(), nullable=True),
        sa.Column("uploaded_by", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=False),
        sa.Column("verified_by", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
        sa.Column("verified_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("file_size > 0", name="ck_guest_document_positive_size"),
        sa.CheckConstraint(
            "document_type IN ('aadhaar_card', 'passport', 'driving_licence', 'pan_card', "
            "'visa', 'booking_confirmation', 'payment_receipt', 'other')",
            name="ck_guest_documents_document_type",
        ),
        sa.CheckConstraint(
            "verification_status IN ('pending', 'verified', 'rejected')",
            name="ck_guest_documents_verification_status",
        ),
    )
    op.create_index("ix_guest_documents_hotel_guest", "guest_documents", ["hotel_id", "guest_id"])
    op.create_index("ix_guest_documents_status_type", "guest_documents", ["verification_status", "document_type"])
    op.create_table(
        "document_verification_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("guest_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=False),
        sa.Column("previous_status", sa.String(20), nullable=False),
        sa.Column("new_status", sa.String(20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_document_verification_history_document_id", "document_verification_history", ["document_id"])


def downgrade():
    op.drop_index("ix_document_verification_history_document_id", table_name="document_verification_history")
    op.drop_table("document_verification_history")
    op.drop_index("ix_guest_documents_status_type", table_name="guest_documents")
    op.drop_index("ix_guest_documents_hotel_guest", table_name="guest_documents")
    op.drop_table("guest_documents")
    op.drop_index("ix_staff_users_username", table_name="staff_users")
    op.drop_index("ix_staff_users_hotel_id", table_name="staff_users")
    op.drop_table("staff_users")
