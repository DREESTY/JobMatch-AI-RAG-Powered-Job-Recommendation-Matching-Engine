from alembic.config import Config

from alembic import command
from app.core.config import BACKEND_DIR


def upgrade_database() -> None:
    """Apply pending Alembic migrations."""
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic").replace("%", "%%"))
    command.upgrade(config, "head")
