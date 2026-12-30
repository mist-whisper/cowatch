"""preview.5 layout梳理: connection decoupled from tabs, one chat, fixed panel height.

These are static guards over the page sources: the behaviours they pin are
DOM wiring (which button switches panes, which button switches chat) that a
rename or a too-wide selector silently breaks, as the connection button
jumping the panel back to pick proved.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "style.css").read_text(encoding="utf-8")


def test_connection_button_is_not_bound_as_a_tab():
    # The bug: connBtn shares the panel-tab look but has no data-panel, and the
    # old '.panel-tab' binding ran showPanel(undefined) -> pick on every click.
    assert "querySelectorAll('.panel-tab[data-panel]')" in APP
    assert "querySelectorAll('.panel-tab')" not in APP
    assert 'id="connBtn"' in HTML and 'data-panel="chat"' not in HTML


def test_tabs_are_pick_subs_members_only():
    for name in ("pick", "subs", "members"):
        assert f'data-panel="{name}"' in HTML
        assert f'data-pane="{name}"' in HTML
    assert 'data-pane="chat"' not in HTML
    assert "panelChat" not in APP and "chatQuick" not in APP


def test_control_bar_chat_button_switches_the_right_column():
    assert "setChat(AP.on ? true : !chatOpen())" in APP
    assert "chatBubbles" not in APP  # the old bubble toggle is gone
    assert 'id="chatBadge"' in HTML  # unread count stays on the switch


def test_panel_body_has_one_fixed_height():
    assert ".panel-body {" in CSS
    assert "height: clamp(380px, 54vh, 540px)" in CSS
    assert "overflow-y: auto" in CSS


def test_connection_overlay_recycles_what_it_covers():
    assert "document.body.classList.toggle('conn-open', open)" in APP
    assert "el.panelBody.inert = open" in APP
    assert "body.conn-open .chat-strip" in CSS
