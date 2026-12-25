import logging


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level.upper(), format="%(asctime)s %(levelname)-7s %(name)s | %(message)s"
    )
    # These log request URLs or bodies at INFO, which may contain keys or resume text.
    for noisy in ("httpx", "httpcore", "google_genai", "pypdf", "sentence_transformers"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
