"""The app's own lines in the log of the server, beside those of uvicorn."""

import logging


class WithoutHealthz(logging.Filter):
    """Drops uvicorn's line about /healthz, which Docker asks for every 30 s."""

    def filter(self, record: logging.LogRecord) -> bool:
        # uvicorn.access: address, method, path with query, HTTP version, status
        return record.args[2:3] != ("/healthz",)


def start_logging() -> None:
    """Show the app's messages from INFO on, without a time: `docker compose logs -t` adds it.

    A pattern of CrowdSec for "login failed ip=…" may expect nothing before these words.
    """
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger("visuai_atelier")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logging.getLogger("uvicorn.access").addFilter(WithoutHealthz())
