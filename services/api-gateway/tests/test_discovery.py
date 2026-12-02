
"""Tests for Lab 5 dynamic service discovery."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from discovery import resolve


def test_resolve_registered_service():
    registry = {
        "catalog-service": "http://127.0.0.1:8082"
    }

    assert resolve("catalog-service", registry) == "http://127.0.0.1:8082"


def test_resolve_unregistered_service():
    registry = {
        "catalog-service": "http://127.0.0.1:8082"
    }

    assert resolve("payments-service", registry) is None


def test_resolve_uses_updated_address():
    registry = {
        "catalog-service": "http://127.0.0.1:8082"
    }

    first_address = resolve("catalog-service", registry)

    registry["catalog-service"] = "http://127.0.0.1:9192"

    second_address = resolve("catalog-service", registry)

    assert first_address == "http://127.0.0.1:8082"
    assert second_address == "http://127.0.0.1:9192"


def test_resolve_removes_trailing_slash():
    registry = {
        "catalog-service": "http://127.0.0.1:8082/"
    }

    assert resolve("catalog-service", registry) == "http://127.0.0.1:8082"


def test_resolve_empty_registry():
    assert resolve("catalog-service", {}) is None

def test_resolve_empty_service_name():
    registry = {
        "catalog-service": "http://127.0.0.1:8082"
    }

    assert resolve("", registry) is None


def test_resolve_empty_address():
    registry = {
        "catalog-service": ""
    }

    assert resolve("catalog-service", registry) is None


def test_resolve_none_address():
    registry = {
        "catalog-service": None
    }

    assert resolve("catalog-service", registry) is None