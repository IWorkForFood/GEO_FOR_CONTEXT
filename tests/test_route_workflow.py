"""Unit-тесты чистых переходов статусов геомаршрута (app/field_data/route_workflow.py)."""

from __future__ import annotations

from app.field_data import route_workflow as rw


def test_editable_only_in_processing() -> None:
    assert rw.editable_in("processing") is True
    assert rw.editable_in("moderation") is False
    assert rw.editable_in("closed") is False


def test_allowed_transitions() -> None:
    assert rw.can_transition("processing", "submit") is True
    assert rw.can_transition("moderation", "close") is True
    assert rw.can_transition("moderation", "return") is True


def test_forbidden_transitions() -> None:
    assert rw.can_transition("processing", "close") is False     # нельзя закрыть минуя модерацию
    assert rw.can_transition("processing", "return") is False
    assert rw.can_transition("closed", "submit") is False
    assert rw.can_transition("moderation", "submit") is False
    assert rw.can_transition("processing", "unknown") is False


def test_target_of() -> None:
    assert rw.target_of("submit") == "moderation"
    assert rw.target_of("return") == "processing"
    assert rw.target_of("close") == "closed"
    assert rw.target_of("bogus") is None


def test_actions_from() -> None:
    assert rw.actions_from("processing") == ["submit"]
    assert set(rw.actions_from("moderation")) == {"return", "close"}
    assert rw.actions_from("closed") == []
