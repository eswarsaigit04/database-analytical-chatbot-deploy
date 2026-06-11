"""
utils/logger.py
===============
Simple slot-based rotating logger for the Database Analytics backend.
Mirrors AI_ChatBOT_Working/backend/knowledge_base/file_attachment/attachment_logger.py.

Creates a new log file every 4 hours (6 slots/day) and keeps the newest 10 files.
Also prints logs to stdout for console visibility in active development / gunicorn runtimes.
"""

import glob
import os
import sys
import datetime
import traceback
from pathlib import Path

# Force UTF-8 encoding for stdout/stderr to support emojis on Windows terminals
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

if sys.stderr.encoding != 'utf-8':
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

# Resolve logs/ directory under backend/
_LOG_DIR = Path(__file__).resolve().parent.parent / "logs"


class SimpleRotatingLogger:
    """
    Highly-compatible, lightweight, slot-based logger mimicking attachment_logger.py.
    """

    def __init__(self):
        self._level = 10  # DEBUG level by default

    def _current_log_path(self) -> Path:
        # Build filename like: logging_info_2026-05-12_08-12.log (4-hour slot, 24 hr clock)
        now        = datetime.datetime.now()
        slot_start = (now.hour // 4) * 4
        slot_end   = slot_start + 4
        name       = f"logging_info_{now.strftime('%Y-%m-%d')}_{slot_start:02d}-{slot_end:02d}.log"
        return _LOG_DIR / name

    def _prune(self):
        # Keep newest 10 log files and delete the rest to avoid disk fill-ups
        files = sorted(glob.glob(str(_LOG_DIR / "logging_info_*.log")))
        while len(files) > 10:
            try:
                os.remove(files.pop(0))
            except OSError:
                pass

    def _write_log(self, level_name: str, message: str):
        try:
            _LOG_DIR.mkdir(parents=True, exist_ok=True)
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            formatted_line = f"[{ts}] [{level_name}] {message}\n"
            
            # Write to file
            with open(self._current_log_path(), "a", encoding="utf-8") as f:
                f.write(formatted_line)
            
            # Output to stdout/stderr for server console observation
            if level_name in ("ERROR", "CRITICAL"):
                sys.stderr.write(formatted_line)
                sys.stderr.flush()
            else:
                sys.stdout.write(formatted_line)
                sys.stdout.flush()
            
            self._prune()
        except Exception as e:
            sys.stderr.write(f"Logging failed: {e}\n")
            sys.stderr.flush()

    def _format_msg(self, msg, *args) -> str:
        msg_str = str(msg)
        if args:
            try:
                return msg_str % args
            except Exception:
                return f"{msg_str} {args}"
        return msg_str

    def debug(self, msg, *args, **kwargs):
        self._write_log("DEBUG", self._format_msg(msg, *args))

    def info(self, msg, *args, **kwargs):
        self._write_log("INFO", self._format_msg(msg, *args))

    def warning(self, msg, *args, **kwargs):
        self._write_log("WARNING", self._format_msg(msg, *args))

    def warn(self, msg, *args, **kwargs):
        self._write_log("WARNING", self._format_msg(msg, *args))

    def error(self, msg, *args, **kwargs):
        self._write_log("ERROR", self._format_msg(msg, *args))

    def critical(self, msg, *args, **kwargs):
        self._write_log("CRITICAL", self._format_msg(msg, *args))

    def log(self, level, msg, *args, **kwargs):
        level_name = "INFO"
        if level >= 50:
            level_name = "CRITICAL"
        elif level >= 40:
            level_name = "ERROR"
        elif level >= 30:
            level_name = "WARNING"
        elif level >= 20:
            level_name = "INFO"
        elif level >= 10:
            level_name = "DEBUG"
        self._write_log(level_name, self._format_msg(msg, *args))

    def exception(self, msg, *args, **kwargs):
        tb_str = traceback.format_exc()
        full_msg = self._format_msg(msg, *args)
        if tb_str and tb_str != "NoneType: None\n":
            full_msg += f"\n{tb_str}"
        self._write_log("ERROR", full_msg)

    def setLevel(self, level):
        self._level = level

    def addHandler(self, handler):
        pass

    def hasHandlers(self) -> bool:
        return True


# Instantiate global logger for importing across backend
logger = SimpleRotatingLogger()
