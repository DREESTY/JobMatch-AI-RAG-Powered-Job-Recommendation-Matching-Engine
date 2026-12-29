import logging
import re


class _HideQuery(logging.Filter):
    """Keeps the one-time code that Google sends out of the access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                re.sub(r"(/auth/google/\w+)\?.*", r"\1", item) if isinstance(item, str) else item
                for item in record.args
            )
        return True


_hide_query = _HideQuery()


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level.upper(), format="%(asctime)s %(levelname)-7s %(name)s | %(message)s"
    )
    # These log request URLs or bodies at INFO, which may contain keys or resume text.
    for noisy in ("httpx", "httpcore", "google_genai", "pypdf", "sentence_transformers"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").addFilter(_hide_query)
