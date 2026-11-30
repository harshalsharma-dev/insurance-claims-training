"""seed default insurance policies

Revision ID: a5f3b2069446
Revises: 2a60a8c98968
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a5f3b2069446"
down_revision: str | Sequence[str] | None = "2a60a8c98968"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade():
    connection = op.get_bind()

    policies = sa.table(
        "policies",
        sa.column("policy_id", sa.Integer),
        sa.column("policy_number", sa.String(20)),
        sa.column("policy_type", sa.String(30)),
    )

    default_policies = [
        {"policy_number": "POL1001", "policy_type": "Motor"},
        {"policy_number": "POL1002", "policy_type": "Health"},
        {"policy_number": "POL1003", "policy_type": "Property"},
    ]

    for policy in default_policies:
        existing_policy = connection.execute(
            sa.select(policies.c.policy_id).where(
                policies.c.policy_number == policy["policy_number"]
            )
        ).first()

        if existing_policy is None:
            connection.execute(policies.insert().values(**policy))


def downgrade():
    connection = op.get_bind()

    connection.execute(sa.text("""
            DELETE FROM policies
            WHERE policy_number IN ('POL1001', 'POL1002', 'POL1003')
        """))
