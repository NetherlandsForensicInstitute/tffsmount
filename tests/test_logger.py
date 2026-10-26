"""The startup log: package version and commit hash, neither of which may stop a mount."""

import logging
import subprocess
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from typing import NoReturn

import pytest

from tffsmount import logger as tffs_logger


def test_a_missing_git_gives_no_hash_rather_than_an_error(monkeypatch: pytest.MonkeyPatch):
    def no_git(*args, **kwargs) -> NoReturn:
        raise FileNotFoundError(2, "No such file or directory", "git")

    monkeypatch.setattr(subprocess, "check_output", no_git)
    assert tffs_logger.get_git_revision_hash(Path(".")) is None


def test_the_version_is_read_from_the_installed_package_metadata(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(tffs_logger, "version", lambda name: {"tffsmount": "1.2.3"}[name])
    assert tffs_logger.get_package_version() == "1.2.3"


def test_running_uninstalled_logs_an_unknown_version(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    def not_installed(name: str) -> NoReturn:
        raise PackageNotFoundError(name)

    monkeypatch.setattr(tffs_logger, "version", not_installed)
    with caplog.at_level(logging.INFO):
        tffs_logger.setup_logging(logging.getLogger("tffsmount.test"))
    assert "tffsmount version: unknown, not installed" in caplog.text
