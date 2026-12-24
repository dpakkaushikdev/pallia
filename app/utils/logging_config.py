"""Centralised loguru configuration.

On a PC: readable lines to stdout and a rotating file under LOG_DIR. On a serverless host (LOG_TO_FILE=false, Vercel):
one JSON object a line, so the platform's log can be searched by request_id or level (Q-7, 24 Dec 2026). Every line
carries the request it belongs to. ``diagnose`` is off everywhere: loguru's default prints the value of every variable
in a traceback, which here means passwords and Aadhaar numbers.
"""
from __future__ import annotations

import json
import sys
import traceback

from loguru import logger

from app.config import settings


_CONFIGURED = False


def json_line(record: dict) -> str:
    line = {"time": record["time"].isoformat(timespec="milliseconds"), "level": record["level"].name,
            "where": f"{record['name']}:{record['function']}:{record['line']}", "request_id": record["extra"].get("request_id", "-"),
            "message": record["message"]}
    if record["exception"]:
        line["traceback"] = "".join(traceback.format_exception(*record["exception"]))
    return json.dumps(line, ensure_ascii=False, default=str)


def setup_logging() -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return

    settings.ensure_dirs()
    logger.remove()
    logger.configure(extra={"request_id": "-"})   # a line outside any request: startup, a script
    if not settings.log_to_file:
        # Serverless (Vercel): stdout is collected by the platform, the disk is
        # ephemeral, and the multiprocessing queue behind enqueue=True isn't available.
        logger.add(lambda message: print(json_line(message.record), flush=True), level=settings.log_level.upper(), diagnose=False)
        _CONFIGURED = True
        logger.info("Logging initialised (level={}, JSON to stdout)", settings.log_level)
        return
    logger.add(
        sys.stdout,
        level=settings.log_level.upper(),
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | {extra[request_id]} | "
            "<cyan>{name}:{function}:{line}</cyan> - <level>{message}</level>"
        ),
        diagnose=False,
    )
    logger.add(
        settings.log_dir / "app.log",
        level=settings.log_level.upper(),
        rotation="10 MB",
        retention="14 days",
        compression="zip",
        enqueue=True,  # safe for multi-process
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {extra[request_id]} | {name}:{function}:{line} - {message}",
        diagnose=False,
    )
    _CONFIGURED = True
    logger.info("Logging initialised (level={})", settings.log_level)
