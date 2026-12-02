"""Tests for the in-memory Registry and its public HTTP contract."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from discovery import resolve
from main import create_app
from registry import Registry

NAME = "catalog-service"
ADDRESS = "http://127.0.0.1:8082"


@pytest.fixture
def client():
    with TestClient(create_app()) as test_client:
        yield test_client


def test_registry_resolves_latest_address_and_returns_a_snapshot():
    registry = Registry()
    assert registry.resolve(NAME) is None
    registry.register(NAME, ADDRESS)
    snapshot = registry.all()

    updated = "http://127.0.0.1:9192"
    registry.register(NAME, updated)
    snapshot.clear()

    assert registry.resolve(NAME) == updated
    assert resolve(NAME, registry.all()) == updated
    assert registry.all() == {NAME: updated}


def test_register_and_list_services(client):
    empty = client.get("/registry/services")
    assert empty.status_code == 200
    assert empty.json() == {}

    response = client.post("/registry/register", json={"name": NAME, "address": ADDRESS})
    assert response.status_code == 200
    assert response.json() == {
        "message": "Service registered successfully",
        "name": NAME,
        "address": ADDRESS,
    }

    services = client.get("/registry/services")
    assert services.status_code == 200
    assert services.json() == {NAME: ADDRESS}


def test_register_replaces_an_existing_address(client):
    client.post("/registry/register", json={"name": NAME, "address": ADDRESS})
    updated = "https://catalog.example:9192"
    response = client.post("/registry/register", json={"name": NAME, "address": updated})
    assert response.status_code == 200
    assert client.get("/registry/services").json() == {NAME: updated}


@pytest.mark.parametrize(
    "payload", [None, {}, {"name": NAME}, {"address": ADDRESS}, {"name": " ", "address": ADDRESS},
                {"name": NAME, "address": " "}],
)
def test_register_rejects_missing_fields(client, payload):
    response = client.post("/registry/register", json=payload)
    assert response.status_code == 400
    assert response.json() == {"error": "Service name and address are required"}


@pytest.mark.parametrize(
    "address", ["ftp://localhost:8082", "localhost:8082", "http://",
                "http://localhost:invalid", "http://host name", 8082],
)
def test_register_rejects_invalid_addresses(client, address):
    response = client.post("/registry/register", json={"name": NAME, "address": address})
    assert response.status_code == 400
    assert response.json() == {"error": "address must be an http(s) URL"}
    assert client.get("/registry/services").json() == {}
