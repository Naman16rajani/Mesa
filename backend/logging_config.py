"""Application logging: timestamped file under backend/logs/ with call-site fields.

Log lines include: asctime, level, caller file, classname, caller func, message.
LLM helpers merge caller context (caller_filename / caller_func) so prompts attribute
to the real caller — these names avoid LogRecord reserved keys (filename, funcName).
"""

from __future__ import annotations

import inspect
import logging
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
LOG_DIR = BACKEND_DIR / "logs"

_configured = False
_log_file_path: Path | None = None


class MesaFormatter(logging.Formatter):
    """Ensures optional caller_* and classname exist; extra must not use reserved keys."""

    def format(self, record: logging.LogRecord) -> str:
        if not hasattr(record, "classname"):
            record.classname = "-"
        if not hasattr(record, "caller_filename"):
            record.caller_filename = record.filename
        if not hasattr(record, "caller_func"):
            record.caller_func = record.funcName
        return super().format(record)


def caller_context() -> dict[str, str]:
    """First stack frame outside llm/logging_config — for attributing LLM logs."""
    skip_names = {"llm.py", "logging_config.py"}
    for fr in inspect.stack()[1:]:
        base = Path(fr.filename).name
        if base in skip_names:
            continue
        mod = inspect.getmodule(fr.frame)
        if mod is not None and mod.__name__.startswith("litellm"):
            continue
        filename = base
        func = fr.function
        cls = "-"
        loc = fr.frame.f_locals
        self_obj = loc.get("self")
        if self_obj is not None:
            try:
                cls = self_obj.__class__.__name__
            except (AttributeError, TypeError):
                pass
        else:
            c = loc.get("cls")
            if c is not None and hasattr(c, "__name__"):
                cls = getattr(c, "__name__", "-")
        return {"caller_filename": filename, "caller_func": func, "classname": cls}
    return {"caller_filename": "-", "caller_func": "-", "classname": "-"}


def setup_logging() -> Path:
    """Configure root logger with one file per process: logs/logs_{datetimestamp}.log.

    Returns path to the log file for this process.
    """
    global _configured, _log_file_path
    if _configured and _log_file_path is not None:
        return _log_file_path

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOG_DIR / f"logs_{stamp}.log"

    fmt = "%(asctime)s | %(levelname)-8s | %(caller_filename)s | %(classname)s | %(caller_func)s | %(message)s"
    formatter = MesaFormatter(fmt, datefmt="%Y-%m-%d %H:%M:%S")

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    root = logging.getLogger()
    # INFO on root keeps third-party DEBUG (e.g. litellm import) out of the file; app uses INFO+ for tracing.
    root.setLevel(logging.INFO)
    root.addHandler(file_handler)

    # Quieter third-party noise; our code uses DEBUG/INFO on module loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("chromadb").setLevel(logging.INFO)
    logging.getLogger("litellm").setLevel(logging.WARNING)

    _configured = True
    _log_file_path = log_path
    logging.getLogger(__name__).info("Logging initialized | log_file=%s", log_path)
    return log_path
