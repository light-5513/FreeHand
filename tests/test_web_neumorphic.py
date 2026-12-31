"""Soft surfaces preserve theme selection, visible keyboard focus and narrow-screen controls."""
from __future__ import annotations

import json

import pytest

from browser_ui import click, key, review_screenshots
import test_web_timeline as timeline

page = timeline.page


@pytest.mark.parametrize("theme,background", [("light", "rgb(224, 229, 236)"), ("dark", "rgb(36, 41, 51)")])
def test_neumorphic_surfaces_and_keyboard_focus(page, theme, background):
    page.eval(f"applyTheme({json.dumps(theme)})")
    assert page.eval("getComputedStyle(document.body).backgroundColor") == background
    assert page.eval("getComputedStyle(document.getElementById('composer')).boxShadow") != "none"
    click(page, "#add-project")
    page.wait_for("!dialog.querySelector('.folder-new').disabled")
    assert page.eval("getComputedStyle(dialog).backgroundColor") == background
    assert "inset" in page.eval("getComputedStyle(dialog.querySelector('.folder-list')).boxShadow")
    assert "inset" in page.eval("getComputedStyle(dialog.querySelector('.folder-path input')).boxShadow")
    assert "inset" not in page.eval("getComputedStyle(dialog.querySelector('.folder-new')).boxShadow")
    click(page, ".folder-path input")
    key(page, "Tab")
    assert page.eval("document.activeElement.textContent") == "Go"
    assert page.eval("document.activeElement.matches(':focus-visible')")
    assert page.eval("getComputedStyle(document.activeElement).outlineStyle") == "solid"
    assert page.eval("getComputedStyle(document.activeElement).outlineWidth") == "2px"
    click(page, ".folder-close")
    page.wait_for("!dialog.open")


def test_system_theme_respects_explicit_light_override(page):
    page.call("Emulation.setEmulatedMedia", {
        "features": [{"name": "prefers-color-scheme", "value": "dark"}],
    })
    page.eval("applyTheme('system')")
    assert page.eval("getComputedStyle(document.body).backgroundColor") == "rgb(36, 41, 51)"
    page.eval("applyTheme('light')")
    assert page.eval("getComputedStyle(document.body).backgroundColor") == "rgb(224, 229, 236)"
    assert page.eval("getComputedStyle(document.getElementById('composer')).boxShadow") != "none"


def test_high_contrast_uses_borders_without_shadows(page):
    page.call("Emulation.setEmulatedMedia", {
        "features": [{"name": "forced-colors", "value": "active"}],
    })
    assert page.eval("matchMedia('(forced-colors: active)').matches")
    assert page.eval("getComputedStyle(document.getElementById('composer')).boxShadow") == "none"
    assert page.eval("getComputedStyle(document.getElementById('composer')).borderTopStyle") == "solid"
    click(page, "#add-project")
    page.wait_for("!dialog.querySelector('.folder-new').disabled")
    assert page.eval("getComputedStyle(dialog.querySelector('.folder-new')).borderTopWidth") == "1px"
    click(page, ".folder-close")
    page.wait_for("!dialog.open")


def test_neumorphic_welcome_and_conversation_layouts(page):
    page.eval("view.overview.ready = true; clearSession()")
    for width, height in [(1440, 900), (390, 740), (320, 620)]:
        page.set_viewport(width, height)
        assert page.eval("document.documentElement.scrollWidth <= innerWidth")
        assert page.eval("$('composer').getBoundingClientRect().right <= innerWidth")
        assert page.eval("$('composer').getBoundingClientRect().bottom <= innerHeight")
        review_screenshots(page, f"neumorphic-welcome-{width}")
    timeline.draw(page, timeline.history(2))
    assert page.eval("getComputedStyle(document.querySelector('.you')).boxShadow") != "none"
    review_screenshots(page, "neumorphic-conversation-mobile")


EDITOR = 'select[aria-label="Open files in"]'


def open_editor_settings(page):
    page.eval("view.overview.ready = true")
    click(page, "#settings")
    page.wait_for(f"Boolean(dialog.querySelector('{EDITOR}'))")
    page.eval(f"window.testEditor = dialog.querySelector('{EDITOR}')")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_settings_dropdown_themes_the_open_picker_and_keeps_native_selection(page, theme):
    open_editor_settings(page)
    page.eval(f"applyTheme('{theme}')")
    assert page.eval("getComputedStyle(testEditor).backgroundColor === getComputedStyle(dialog).backgroundColor")
    assert page.eval("getComputedStyle(testEditor).boxShadow") != "none"
    if not page.eval("CSS.supports('appearance: base-select') && CSS.supports('selector(select::picker(select))')"):
        pytest.skip("This browser renders option lists outside the page")
    click(page, EDITOR)
    page.wait_for("testEditor.matches(':open')")
    assert page.eval("""(() => {
        const menu = getComputedStyle(testEditor, '::picker(select)');
        const selected = getComputedStyle(testEditor.selectedOptions[0]);
        return menu.appearance === 'base-select' && menu.backgroundColor === getComputedStyle(dialog).backgroundColor
          && menu.boxShadow !== 'none' && parseFloat(menu.borderRadius) > 0
          && getComputedStyle(testEditor).boxShadow.includes('inset') && selected.boxShadow.includes('inset')
          && selected.color !== getComputedStyle(testEditor.options[1]).color;
    })()""")
    key(page, "ArrowDown")
    key(page, "Escape")
    assert page.eval("dialog.open && !testEditor.matches(':open') && testEditor.value === 'code'")
    click(page, EDITOR)
    key(page, "ArrowDown")
    key(page, "Enter")
    page.wait_for("recall('freehand.editor') === 'cursor' && !testEditor.matches(':open')")
    click(page, EDITOR)
    click(page, EDITOR + ' option[value="zed"]')
    page.wait_for("recall('freehand.editor') === 'zed' && !testEditor.matches(':open')")


def test_settings_dropdown_fits_long_options_on_a_phone(page):
    open_editor_settings(page)
    page.set_viewport(320, 620)
    page.eval("testEditor.options[0].textContent = 'A-very-long-editor-name'.repeat(5)")
    assert page.eval("""(() => {
        const row = testEditor.closest('.card'), nav = dialog.querySelector('.settings-select');
        return row.scrollWidth <= row.clientWidth && nav.scrollHeight <= nav.clientHeight
          && testEditor.getBoundingClientRect().top >= row.querySelector('.what').getBoundingClientRect().bottom;
    })()""")
    if page.eval("getComputedStyle(testEditor).appearance === 'base-select'"):
        assert page.eval("testEditor.scrollWidth <= testEditor.clientWidth")
        click(page, EDITOR)
        page.wait_for("testEditor.matches(':open')")
        assert page.eval("""[...testEditor.options].every(option => {
            const r = option.getBoundingClientRect();
            return r.width > 0 && r.left >= 0 && r.right <= innerWidth && option.scrollWidth <= option.clientWidth;
        })""")


def test_forced_colors_keep_the_system_dropdown(page):
    page.call("Emulation.setEmulatedMedia", {"features": [{"name": "forced-colors", "value": "active"}]})
    open_editor_settings(page)
    assert page.eval("getComputedStyle(testEditor).appearance") == "auto"
    assert page.eval("getComputedStyle(testEditor).borderTopStyle") == "solid"
