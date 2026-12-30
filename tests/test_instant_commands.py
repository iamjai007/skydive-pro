"""Tests for Freefall-inspired <1ms instant commands."""

from skydive_pro.instant import InstantCommandMatcher
from skydive_pro.models import ActionType


def test_scroll_and_repeat_commands():
    m = InstantCommandMatcher()
    c1 = m.match("scroll down 4")
    assert c1 is not None and c1.proposal is not None
    assert c1.proposal.action == ActionType.SCROLL and c1.proposal.delta == 4

    c2 = m.match("again")
    assert c2 is not None and c2.proposal is not None and c2.proposal.delta == 4

    c3 = m.match("a little more")
    assert c3 is not None and c3.proposal is not None and c3.proposal.delta == 1


def test_hotkeys_quoted_text_and_open():
    m = InstantCommandMatcher()
    assert m.match("next tab").chord == "ctrl+tab"
    assert m.match("zoom in").chord == "ctrl+="
    assert m.match("press control+t").chord == "ctrl+t"
    assert m.match("minimize everything").chord == "win+d"
    assert m.match("minimize all tabs that you see").chord == "win+d"
    assert m.match("please hide all windows").chord == "win+d"
    assert m.match("show desktop").chord == "win+d"
    assert m.match("restore all windows").chord == "win+shift+m"
    assert m.match("restore all the windows").chord == "win+shift+m"

    tq = m.match("type exactly 'Hello, Founder Labs'")
    assert tq is not None and tq.proposal is not None
    assert tq.proposal.text == "Hello, Founder Labs"

    tq2 = m.match("type exact 'Hello Skydive Pro!'")
    assert tq2 is not None and tq2.proposal is not None
    assert tq2.proposal.text == "Hello Skydive Pro!"

    op = m.match("open github.com/trending.")
    assert op is not None and op.target == "https://github.com/trending"

    # Complex multi-step prompt must NOT be hijacked by instant parser
    assert m.match("Click the blank practice field. Type Hello, Founder Labs exactly once. Verify and stop.") is None
