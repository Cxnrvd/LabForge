"""Every DockerRole healthcheck must be a compose-valid dict.

The bloodhound-ce-postgres and bloodhound-ce-neo4j entries used raw numbers for
`interval` / `retries` / `start`, with `start` instead of `start_period`. Compose
rejects such a file (interval must be a duration string, start_period is the
right key), so the whole lab failed to render. This test keeps that from
coming back: every role that carries a healthcheck must use the compose keys
and durations compose understands.
"""

from __future__ import annotations

import re

import pytest

from labforge_core.services.docker_roles import DOCKER_ROLES

_DURATION = re.compile(r"^\d+(ms|s|m|h)$")
_ALLOWED_KEYS = {"test", "interval", "timeout", "retries", "start_period", "start_interval", "disable"}


def _roles_with_healthchecks():
    for role_id, role in DOCKER_ROLES.items():
        hc = role.healthcheck
        if hc:
            yield role_id, hc


@pytest.mark.parametrize("role_id, hc", list(_roles_with_healthchecks()))
def test_healthcheck_shape_is_compose_valid(role_id: str, hc: dict) -> None:
    unknown = set(hc) - _ALLOWED_KEYS
    assert not unknown, f"{role_id}: compose does not accept keys {unknown}"

    for key in ("interval", "timeout", "start_period", "start_interval"):
        if key in hc:
            value = hc[key]
            assert isinstance(value, str) and _DURATION.match(value), (
                f"{role_id}.{key} must be a duration string like '5s', got {value!r}"
            )

    if "retries" in hc:
        assert isinstance(hc["retries"], int), f"{role_id}.retries must be an int"

    if "test" in hc:
        assert isinstance(hc["test"], (list, str)), f"{role_id}.test must be list or str"
