"""Basic tests for S5 alert rule CRUD and rule-matching logic."""
import pytest
from types import SimpleNamespace
from app.messaging.handlers import _condition_matches


def _make_rule(event_type="machine.state.changed", key=None, value=None) -> SimpleNamespace:
    return SimpleNamespace(
        name="test",
        event_type=event_type,
        condition_key=key,
        condition_value=value,
        is_active=True,
    )


def test_condition_matches_no_filter():
    rule = _make_rule(key=None)
    assert _condition_matches(rule, {"new_state": "FAULT"}) is True
    assert _condition_matches(rule, {}) is True


def test_condition_matches_key_value_hit():
    rule = _make_rule(key="new_state", value="FAULT")
    assert _condition_matches(rule, {"new_state": "FAULT"}) is True


def test_condition_matches_key_value_miss():
    rule = _make_rule(key="new_state", value="FAULT")
    assert _condition_matches(rule, {"new_state": "RUNNING"}) is False


def test_condition_matches_missing_key():
    rule = _make_rule(key="new_state", value="FAULT")
    assert _condition_matches(rule, {}) is False


def test_condition_matches_string_coercion():
    rule = _make_rule(key="severity", value="1")
    assert _condition_matches(rule, {"severity": 1}) is True
