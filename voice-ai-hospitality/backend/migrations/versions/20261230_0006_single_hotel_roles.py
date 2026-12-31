"""Use Guest, Staff, and Admin roles for the single-hotel application.

Revision ID: 20261230_0006
Revises: 20261230_0005
"""
from alembic import op
import sqlalchemy as sa


revision = "20261230_0006"
down_revision = "20261230_0005"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("staff_users") as batch:
        batch.drop_constraint("ck_staff_users_role", type_="check")

    op.execute(sa.text(
        "UPDATE staff_users SET role = CASE "
        "WHEN role IN ('super_admin', 'hotel_admin') THEN 'admin' "
        "WHEN role IN ('receptionist', 'document_reviewer') THEN 'staff' "
        "ELSE role END"
    ))

    connection = op.get_bind()
    hotel_count = connection.execute(sa.text("SELECT COUNT(*) FROM hotels")).scalar_one()
    if hotel_count == 1:
        op.execute(sa.text(
            "UPDATE staff_users SET hotel_id = (SELECT id FROM hotels) WHERE hotel_id IS NULL"
        ))

    with op.batch_alter_table("staff_users") as batch:
        batch.create_check_constraint(
            "ck_staff_users_role",
            "role IN ('admin', 'staff', 'guest')",
        )


def downgrade():
    with op.batch_alter_table("staff_users") as batch:
        batch.drop_constraint("ck_staff_users_role", type_="check")

    op.execute(sa.text(
        "UPDATE staff_users SET role = CASE "
        "WHEN role = 'admin' THEN 'hotel_admin' "
        "WHEN role = 'staff' THEN 'receptionist' "
        "ELSE role END"
    ))

    with op.batch_alter_table("staff_users") as batch:
        batch.create_check_constraint(
            "ck_staff_users_role",
            "role IN ('super_admin', 'hotel_admin', 'receptionist', 'guest')",
        )
