"""Add customer accounts, property profiles, requests, callbacks, and activity.

Revision ID: 20261229_0003
Revises: 20261229_0002
"""
from alembic import op
import sqlalchemy as sa

revision = "20261229_0003"
down_revision = "20261229_0002"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("staff_users") as batch:
        batch.drop_constraint("ck_staff_users_role", type_="check")
        batch.create_check_constraint(
            "ck_staff_users_role",
            "role IN ('super_admin', 'hotel_admin', 'receptionist', 'document_reviewer', 'guest')",
        )
        batch.add_column(sa.Column("full_name", sa.String(180), nullable=True))
        batch.add_column(sa.Column("email", sa.String(180), nullable=True))
        batch.add_column(sa.Column("phone", sa.String(40), nullable=True))
        batch.add_column(sa.Column("updated_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
    op.execute("UPDATE staff_users SET updated_at = created_at WHERE updated_at IS NULL")
    with op.batch_alter_table("staff_users") as batch:
        batch.alter_column("updated_at", existing_type=sa.DateTime(), nullable=False)
    op.create_index("ix_staff_users_email", "staff_users", ["email"], unique=True)

    hotel_columns = [
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("location", sa.String(180), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("contact_phone", sa.String(40), nullable=True),
        sa.Column("contact_email", sa.String(180), nullable=True),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column("images", sa.JSON(), nullable=True),
        sa.Column("amenities", sa.JSON(), nullable=True),
        sa.Column("room_categories", sa.JSON(), nullable=True),
        sa.Column("check_in_time", sa.String(20), nullable=True),
        sa.Column("check_out_time", sa.String(20), nullable=True),
        sa.Column("restaurant_name", sa.String(180), nullable=True),
        sa.Column("restaurant_info", sa.Text(), nullable=True),
        sa.Column("facilities", sa.JSON(), nullable=True),
        sa.Column("services", sa.JSON(), nullable=True),
    ]
    for column in hotel_columns:
        op.add_column("hotels", column)

    with op.batch_alter_table("guests") as batch:
        batch.add_column(sa.Column("account_user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_guests_account_user_id_staff_users",
            "staff_users",
            ["account_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_unique_constraint("uq_guests_account_user_id", ["account_user_id"])

    with op.batch_alter_table("calls") as batch:
        batch.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_calls_user_id_staff_users", "staff_users", ["user_id"], ["id"])
        batch.add_column(sa.Column("handled_by", sa.String(20), nullable=False, server_default="ai"))
    op.create_index("ix_calls_user_id", "calls", ["user_id"])

    op.create_table(
        "service_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_number", sa.String(24), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=False),
        sa.Column("hotel_id", sa.Integer(), sa.ForeignKey("hotels.id"), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("room_number", sa.String(30), nullable=True),
        sa.Column("priority", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("assigned_staff_id", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=True),
        sa.Column("attachment_key", sa.String(180), nullable=True),
        sa.Column("attachment_name", sa.String(255), nullable=True),
        sa.Column("attachment_mime_type", sa.String(80), nullable=True),
        sa.Column("preferred_service_time", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "category IN ('housekeeping', 'maintenance', 'room_service', 'food_beverages', "
            "'laundry', 'transportation', 'general_enquiry', 'complaint', 'other')",
            name="ck_service_requests_category",
        ),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="ck_service_requests_priority"),
        sa.CheckConstraint(
            "status IN ('submitted', 'acknowledged', 'in_progress', 'waiting_for_guest', 'resolved', 'cancelled')",
            name="ck_service_requests_status",
        ),
    )
    op.create_index("ix_service_requests_request_number", "service_requests", ["request_number"], unique=True)
    op.create_index("ix_service_requests_hotel_status", "service_requests", ["hotel_id", "status"])
    op.create_index("ix_service_requests_user_created", "service_requests", ["user_id", "created_at"])
    op.create_table(
        "request_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.Integer(), sa.ForeignKey("service_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("previous_status", sa.String(30), nullable=True),
        sa.Column("new_status", sa.String(30), nullable=False),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_request_history_request_id", "request_history", ["request_id"])
    op.create_table(
        "callback_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=False),
        sa.Column("hotel_id", sa.Integer(), sa.ForeignKey("hotels.id"), nullable=False),
        sa.Column("phone_number", sa.String(40), nullable=False),
        sa.Column("preferred_time", sa.String(180), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'acknowledged', 'completed', 'cancelled')",
            name="ck_callback_requests_status",
        ),
    )
    op.create_index("ix_callback_requests_user_id", "callback_requests", ["user_id"])
    op.create_index("ix_callback_requests_hotel_status", "callback_requests", ["hotel_id", "status"])
    op.create_table(
        "user_activity",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=True),
        sa.Column("target_user_id", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=False),
        sa.Column("hotel_id", sa.Integer(), sa.ForeignKey("hotels.id"), nullable=True),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("details", sa.String(240), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_user_activity_target_user_id", "user_activity", ["target_user_id"])
    op.create_index("ix_user_activity_hotel_id", "user_activity", ["hotel_id"])


def downgrade():
    op.drop_index("ix_user_activity_hotel_id", table_name="user_activity")
    op.drop_index("ix_user_activity_target_user_id", table_name="user_activity")
    op.drop_table("user_activity")
    op.drop_index("ix_callback_requests_hotel_status", table_name="callback_requests")
    op.drop_index("ix_callback_requests_user_id", table_name="callback_requests")
    op.drop_table("callback_requests")
    op.drop_index("ix_request_history_request_id", table_name="request_history")
    op.drop_table("request_history")
    op.drop_index("ix_service_requests_user_created", table_name="service_requests")
    op.drop_index("ix_service_requests_hotel_status", table_name="service_requests")
    op.drop_index("ix_service_requests_request_number", table_name="service_requests")
    op.drop_table("service_requests")
    op.drop_index("ix_calls_user_id", table_name="calls")
    with op.batch_alter_table("calls") as batch:
        batch.drop_column("handled_by")
        batch.drop_constraint("fk_calls_user_id_staff_users", type_="foreignkey")
        batch.drop_column("user_id")
    with op.batch_alter_table("guests") as batch:
        batch.drop_constraint("uq_guests_account_user_id", type_="unique")
        batch.drop_constraint("fk_guests_account_user_id_staff_users", type_="foreignkey")
        batch.drop_column("account_user_id")
    for name in (
        "services", "facilities", "restaurant_info", "restaurant_name", "check_out_time",
        "check_in_time", "room_categories", "amenities", "images", "image_url",
        "contact_email", "contact_phone", "description", "location", "address",
    ):
        op.drop_column("hotels", name)
    op.drop_index("ix_staff_users_email", table_name="staff_users")
    with op.batch_alter_table("staff_users") as batch:
        batch.drop_column("deleted_at")
        batch.drop_column("updated_at")
        batch.drop_column("phone")
        batch.drop_column("email")
        batch.drop_column("full_name")
        batch.drop_constraint("ck_staff_users_role", type_="check")
        batch.create_check_constraint(
            "ck_staff_users_role",
            "role IN ('super_admin', 'hotel_admin', 'receptionist', 'document_reviewer')",
        )
