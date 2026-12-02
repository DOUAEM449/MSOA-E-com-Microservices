
"""
Lab 5 — Dynamic Service Discovery.

Owner: Amal.

Resolve a logical service name using the in-memory Service Registry.
No service address is hardcoded in this module.
"""

from collections.abc import Mapping
from typing import Optional


def resolve(
    service_name: str,
    registry: Mapping[str, str],
) -> Optional[str]:
    """
    Return the registered address for a logical service name.

    Return None when the service is not registered.
    The Gateway is responsible for returning HTTP 503 in that case.
    """
    address = registry.get(service_name)

    if not address:
        return None

    return address.rstrip("/")
