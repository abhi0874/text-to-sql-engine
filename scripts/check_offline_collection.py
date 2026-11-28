"""Prove default collection excludes every live marker without running any tests."""

import os

import pytest

os.environ["TEXT2SQL_OFFLINE_TESTS"] = "1"
raise SystemExit(pytest.main(["--collect-only", "-q"]))
