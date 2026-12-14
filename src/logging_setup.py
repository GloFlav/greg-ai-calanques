"""Logging structure JSON avec elapsed_ms, niveau, contexte."""

import logging
import json
import sys
import time
from datetime import datetime
from contextlib import contextmanager


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for attr in ("elapsed_ms", "cost_usd", "tokens_in", "tokens_out",
                     "model", "source_file", "obs_id", "action"):
            val = getattr(record, attr, None)
            if val is not None:
                payload[attr] = val
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(level: str = "INFO", json_output: bool = False) -> logging.Logger:
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    handler = logging.StreamHandler(sys.stderr)
    if json_output:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        ))
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    return logging.getLogger("greg")


@contextmanager
def timed(logger: logging.Logger, label: str, **extra):
    t0 = time.time()
    try:
        yield
    finally:
        elapsed_ms = int((time.time() - t0) * 1000)
        logger.info(label, extra={"elapsed_ms": elapsed_ms, **extra})
