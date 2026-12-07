"""Logging to a file, with secrets removed from every message."""

import logging
import re
from pathlib import Path

SECRET_PATTERNS = [
    (
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
        "[REDACTED PRIVATE KEY]",
    ),
    (
        re.compile(
            r"""(?i)(["']?\b(?:password|passwd|passphrase|secret|token)\b["']?\s*[=:]\s*)"""
            r"""("[^"]*"|'[^']*'|[^\s,}]+)"""
        ),
        r"\1[REDACTED]",
    ),
]


def redact(text):
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RedactingFormatter(logging.Formatter):
    """Redact the complete log line, including any traceback."""

    def format(self, record):
        return redact(super().format(record))


def setup_logging(log_file, verbose=False):
    log_file = Path(log_file)
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("nettoolkit")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setFormatter(
        RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.propagate = False

    # These libraries can log session details that this project does not need.
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
    logging.getLogger("netmiko").setLevel(logging.CRITICAL)
