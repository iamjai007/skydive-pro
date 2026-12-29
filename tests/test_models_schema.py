"""Unit tests for strict ActionProposal JSON schema rejection (Founder Labs #14, #24)."""

import pytest

from skydive_pro.models import ActionProposal, ActionType
from skydive_pro.providers.base import ProviderCallError, parse_strict_action_json


def test_valid_click_type_scroll_done():
    p_click = parse_strict_action_json(
        '{"action":"click","target":"Field","x":0.4,"y":0.3,"expected_change":"Focused","reason":"Focus field"}'
    )
    assert p_click.action == ActionType.CLICK

    p_type = parse_strict_action_json(
        '{"action":"type_text","target":"Practice field","text":"Hello, Founder Labs","expected_change":"Field shows Hello, Founder Labs","reason":"Enter the requested greeting"}'
    )
    assert p_type.text == "Hello, Founder Labs"

    p_scroll = parse_strict_action_json(
        '{"action":"scroll","target":"Page","delta":3,"expected_change":"Scrolled down","reason":"Reveal lower text"}'
    )
    assert p_scroll.delta == 3

    p_done = parse_strict_action_json(
        '{"action":"done","target":"Task","expected_change":"Done","reason":"Verified visible"}'
    )
    assert p_done.action == ActionType.DONE


def test_rejects_unknown_fields():
    with pytest.raises(ProviderCallError) as exc:
        parse_strict_action_json(
            '{"action":"click","target":"X","x":0.5,"y":0.5,"shell":"rm -rf /","expected_change":"x","reason":"x"}'
        )
    assert exc.value.category == "schema"


def test_rejects_multiple_actions_list():
    with pytest.raises(ProviderCallError) as exc:
        parse_strict_action_json(
            '[{"action":"click","target":"A","x":0.1,"y":0.1,"expected_change":"x","reason":"x"}]'
        )
    assert exc.value.category == "schema"


@pytest.mark.parametrize("bad_action", ["run_shell", "powershell", "delete_file", "double_click"])
def test_rejects_disallowed_actions(bad_action):
    with pytest.raises(ProviderCallError):
        parse_strict_action_json(
            f'{{"action":"{bad_action}","target":"X","expected_change":"x","reason":"x"}}'
        )


@pytest.mark.parametrize("x,y", [(-0.01, 0.5), (1.01, 0.5), (0.5, -0.2), (0.5, 1.5)])
def test_rejects_out_of_range_coordinates(x, y):
    with pytest.raises(Exception):
        ActionProposal(action=ActionType.CLICK, target="X", x=x, y=y, expected_change="x", reason="x")


def test_rejects_oversized_text_and_scroll():
    with pytest.raises(Exception):
        ActionProposal(
            action=ActionType.TYPE_TEXT,
            target="Field",
            text="A" * 501,
            expected_change="x",
            reason="x",
        )
    with pytest.raises(Exception):
        ActionProposal(
            action=ActionType.SCROLL,
            target="Doc",
            delta=25,
            expected_change="x",
            reason="x",
        )
    with pytest.raises(Exception):
        ActionProposal(
            action=ActionType.SCROLL,
            target="Doc",
            delta=0,
            expected_change="x",
            reason="x",
        )
