"""Remove Document Reviewer role and grant scoped review permissions.

Revision ID: 20261229_0004
Revises: 20261229_0003
"""
from alembic import op
import sqlalchemy as sa


revision = "20261229_0004"
down_revision = "20261229_0003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text(
        "INSERT INTO user_activity (actor_id, target_user_id, hotel_id, action, details, created_at) "
        "SELECT NULL, id, hotel_id, 'role_migrated', "
        "CASE WHEN active THEN "
        "'Document Reviewer role removed; previous_active=true; disabled pending administrator review.' "
        "ELSE 'Document Reviewer role removed; previous_active=false; disabled pending administrator review.' "
        "END, CURRENT_TIMESTAMP "
        "FROM staff_users WHERE role = 'document_reviewer'"
    ))
    op.execute(sa.text(
        "UPDATE staff_users SET role = 'receptionist', active = FALSE "
        "WHERE role = 'document_reviewer'"
    ))

    with op.batch_alter_table("staff_users") as batch:
        batch.drop_constraint("ck_staff_users_role", type_="check")
        batch.create_check_constraint(
            "ck_staff_users_role",
            "role IN ('super_admin', 'hotel_admin', 'receptionist', 'guest')",
        )
        batch.add_column(sa.Column("can_review_documents", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute(sa.text(
        "UPDATE staff_users SET can_review_documents = TRUE "
        "WHERE id IN (SELECT target_user_id FROM user_activity WHERE action = 'role_migrated')"
    ))

    with op.batch_alter_table("guest_documents") as batch:
        batch.add_column(sa.Column("assigned_reviewer_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_guest_documents_assigned_reviewer_id_staff_users",
            "staff_users",
            ["assigned_reviewer_id"],
            ["id"],
        )
    op.create_index(
        "ix_guest_documents_assigned_reviewer_id",
        "guest_documents",
        ["assigned_reviewer_id"],
    )
    op.create_table(
        "document_review_assignment_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "document_id",
            sa.Integer(),
            sa.ForeignKey("guest_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_reviewer_id", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=True),
        sa.Column("new_reviewer_id", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=True),
        sa.Column("assigned_by", sa.Integer(), sa.ForeignKey("staff_users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index(
        "ix_document_review_assignment_history_document_id",
        "document_review_assignment_history",
        ["document_id"],
    )


def downgrade():
    op.drop_index(
        "ix_document_review_assignment_history_document_id",
        table_name="document_review_assignment_history",
    )
    op.drop_table("document_review_assignment_history")
    op.drop_index("ix_guest_documents_assigned_reviewer_id", table_name="guest_documents")
    with op.batch_alter_table("guest_documents") as batch:
        batch.drop_constraint(
            "fk_guest_documents_assigned_reviewer_id_staff_users",
            type_="foreignkey",
        )
        batch.drop_column("assigned_reviewer_id")

    with op.batch_alter_table("staff_users") as batch:
        batch.drop_constraint("ck_staff_users_role", type_="check")
        batch.create_check_constraint(
            "ck_staff_users_role",
            "role IN ('super_admin', 'hotel_admin', 'receptionist', 'document_reviewer', 'guest')",
        )

    connection = op.get_bind()
    previous_accounts = connection.execute(sa.text(
        "SELECT target_user_id, details FROM user_activity "
        "WHERE action = 'role_migrated' "
        "AND details LIKE 'Document Reviewer role removed; previous_active=%'"
    )).mappings().all()
    for account in previous_accounts:
        previous_active = "previous_active=true;" in account["details"]
        connection.execute(sa.text(
            "UPDATE staff_users SET role = 'document_reviewer', active = :active "
            "WHERE id = :staff_user_id AND role = 'receptionist' AND can_review_documents = TRUE"
        ), {"staff_user_id": account["target_user_id"], "active": previous_active})
    with op.batch_alter_table("staff_users") as batch:
        batch.drop_column("can_review_documents")
