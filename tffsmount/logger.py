import logging
import subprocess
import sys
from getpass import getuser
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from socket import gethostname
from typing import Optional

FORMATTER = logging.Formatter("%(asctime)s — %(name)s — %(levelname)s — %(message)s")


def setup_logging(logger: logging.Logger, loglevel: int = logging.INFO) -> logging.Logger:
    logger.setLevel(loglevel)
    logger.addHandler(get_console_handler())

    logger.info("Logging started")
    logger.info(f"tffsmount version: {get_package_version() or 'unknown, not installed'}")
    logger.info(f"Python version: {sys.version}")
    logger.info(f"Script started by {getuser()} on {gethostname()}")
    logger.info(f"Called with sys.argv:\n {' '.join(sys.argv)}")
    rev_hash = get_git_revision_hash(Path(sys.argv[0]).parent)
    if rev_hash:
        logger.info(f"Current commit hash: {rev_hash}")
    else:
        logger.warning("This script is not in a git repository!")
    return logger


def get_console_handler() -> logging.StreamHandler:
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(FORMATTER)
    return console_handler


def get_package_version() -> Optional[str]:
    try:
        return version("tffsmount")
    except PackageNotFoundError:
        return None


def get_git_revision_hash(git_dir: Path) -> Optional[str]:
    try:
        output = subprocess.check_output(["git", "-C", str(git_dir), "rev-parse", "HEAD"], stderr=subprocess.DEVNULL)
        return output.decode("utf8").rstrip()
    # OSError: git is not installed.
    except (subprocess.CalledProcessError, OSError):
        return None
