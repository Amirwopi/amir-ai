"""Typed UI transport routes for rename/reopen and bearer handling (Phase 11)."""

from pathlib import Path

import pytest

from app.ui import UiRequest, UiRoute, UiSessionStore, UiTransport


def _transport(tmp_path: Path) -> UiTransport:
    return UiTransport(UiSessionStore(tmp_path / "sessions.jsonl"))


def test_rename_and_reopen_routes_round_trip(tmp_path: Path):
    transport = _transport(tmp_path)
    created = transport.handle(UiRequest(route=UiRoute.SESSION_CREATE, title="Draft"))
    session_id = created.body.session_id

    renamed = transport.handle(
        UiRequest(route=UiRoute.SESSION_RENAME, session_id=session_id, title="Reviewed")
    )
    assert renamed.body.title == "Reviewed"
    assert renamed.route is UiRoute.SESSION_RENAME

    archived = transport.handle(UiRequest(route=UiRoute.SESSION_ARCHIVE, session_id=session_id))
    assert archived.body.archived is True

    reopened = transport.handle(UiRequest(route=UiRoute.SESSION_REOPEN, session_id=session_id))
    assert reopened.body.archived is False
    assert reopened.route is UiRoute.SESSION_REOPEN


def test_rename_route_requires_a_title(tmp_path: Path):
    transport = _transport(tmp_path)
    created = transport.handle(UiRequest(route=UiRoute.SESSION_CREATE))
    with pytest.raises(ValueError, match="title is required"):
        transport.handle(
            UiRequest(route=UiRoute.SESSION_RENAME, session_id=created.body.session_id)
        )


def test_reopen_route_requires_a_known_session(tmp_path: Path):
    transport = _transport(tmp_path)
    with pytest.raises((KeyError, ValueError)):
        transport.handle(UiRequest(route=UiRoute.SESSION_REOPEN, session_id="missing"))


def test_ui_requests_carry_bearer_token_field():
    request = UiRequest(route=UiRoute.SESSION_LIST, bearer_token="secret")
    assert request.bearer_token == "secret"
    assert UiRequest(route=UiRoute.SESSION_LIST).bearer_token is None
