"""Initial schema."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    for statement in Path(__file__).with_suffix(".sql").read_text().split("\n\n"):
        # asyncpg accepts one statement per call.
        if not statement.lstrip().startswith("--"):
            connection.exec_driver_sql(statement)


def downgrade() -> None:
    raise NotImplementedError("Restore from a backup instead: this would delete trading history")
