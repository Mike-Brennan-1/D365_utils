import logging
import os
import sys

from dotenv import load_dotenv

REQUIRED_VARS = ("CLIENT_ID", "CLIENT_SECRET", "TENANT_ID", "CRM_URL")


def setup_logger(name: str) -> logging.Logger:
    """Return a logger that writes to stdout.

    The level comes from the ``LOG_LEVEL`` environment variable (or ``.env``)
    and defaults to ``INFO``.
    """
    load_dotenv()

    logger = logging.getLogger(name)
    logger.setLevel((os.getenv("LOG_LEVEL") or "INFO").upper())
    logger.propagate = False

    # Check the logger's own handlers only: hasHandlers() also counts the root
    # logger's, which are never used because propagation is off.
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(name)s | %(levelname)s | %(message)s",
                "%Y-%m-%d %H:%M:%S",
            )
        )
        logger.addHandler(handler)

    return logger


def load_env() -> dict[str, str]:
    """Load the Dataverse settings from the environment or a ``.env`` file.

    Real environment variables take precedence over ``.env`` values.

    Raises:
        RuntimeError: If any required variable is missing or empty.
    """
    load_dotenv()

    settings = {key: os.getenv(key, "").strip() for key in REQUIRED_VARS}
    missing = [key for key, value in settings.items() if not value]

    if missing:
        raise RuntimeError(
            f"Missing required environment variables: {', '.join(missing)}. "
            "Set them in the environment or in a .env file."
        )

    return settings
