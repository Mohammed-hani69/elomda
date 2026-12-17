"""grant POS permissions to the existing admin role

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-17

"""
from alembic import op
import sqlalchemy as sa


revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT roles.id, permissions.id
        FROM roles
        JOIN permissions ON permissions.code IN (
            'pos.use', 'pos.close', 'pos.register.manage'
        )
        WHERE roles.code = 'admin'
          AND NOT EXISTS (
              SELECT 1
              FROM role_permissions
              WHERE role_permissions.role_id = roles.id
                AND role_permissions.permission_id = permissions.id
          )
    """))


def downgrade():
    op.execute(sa.text("""
        DELETE FROM role_permissions
        WHERE role_id IN (SELECT id FROM roles WHERE code = 'admin')
          AND permission_id IN (
              SELECT id FROM permissions
              WHERE code IN ('pos.use', 'pos.close', 'pos.register.manage')
          )
    """))