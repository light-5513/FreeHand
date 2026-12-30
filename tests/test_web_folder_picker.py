"""Project folder selection stays on the server filesystem, without uploading files or calling a model."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlencode

import pytest

from browser_ui import click, key
from freehand import server, session
import test_server
import test_web_timeline as timeline
from test_web_daily import hold_requests

client = test_server.client
page = timeline.page


def test_folder_listing_requires_auth_and_lists_only_directories(client, tmp_path):
    tmp_path = tmp_path / "folders"
    tmp_path.mkdir()
    route = "/api/folders?" + urlencode({"path": str(tmp_path)})
    for name in ["zebra", "Alpha", ".hidden", "项目 space"]:
        (tmp_path / name).mkdir()
    (tmp_path / "secret.txt").write_text("not returned", encoding="utf-8")
    assert client.request("/api/folders", token=False)[0] == 403
    status, data = client.request(route)
    assert status == 200
    assert data["path"] == str(tmp_path.resolve())
    assert data["parent"] == str(tmp_path.parent.resolve())
    assert [row["name"] for row in data["folders"]] == [".hidden", "Alpha", "zebra", "项目 space"]
    assert all(set(row) == {"name", "path"} for row in data["folders"])
    assert data["home"] == str(Path.home()) and str(tmp_path.anchor) in data["roots"]
    assert data["truncated"] is False
    assert client.request(route + "&q=ALP")[1]["folders"] == [
        {"name": "Alpha", "path": str(tmp_path / "Alpha")}]
    assert not session.all_sessions()


@pytest.mark.parametrize("raw", ["missing", "file.txt", "bad\x00path"])
def test_invalid_folder_is_a_readable_client_error(client, tmp_path, raw):
    (tmp_path / "file.txt").write_text("file", encoding="utf-8")
    status, data = client.request("/api/folders?" + urlencode({"path": raw}))
    assert status == 400 and data["error"]


def test_folder_listing_navigation_home_root_and_limit(client, tmp_path, monkeypatch):
    (tmp_path / "child").mkdir()
    status, data = client.request("/api/folders?path=child")
    assert status == 200 and data["path"] == str(tmp_path / "child") and not data["folders"]
    assert client.request("/api/folders?" + urlencode({"path": "~"}))[1]["path"] == str(Path.home().resolve())
    root = client.request("/api/folders?" + urlencode({"path": tmp_path.anchor}))[1]
    assert root["parent"] is None
    monkeypatch.setattr(server, "FOLDERS_MAX", 2)
    for name in ["a", "b", "zzz"]:
        (tmp_path / name).mkdir()
    data = client.request("/api/folders")[1]
    assert data["truncated"] and [row["name"] for row in data["folders"]] == ["a", "b"]
    data = client.request("/api/folders?q=zzz")[1]
    assert not data["truncated"] and data["folders"][0]["name"] == "zzz"


def test_folder_permission_error(tmp_path, monkeypatch):
    def denied(path):
        raise PermissionError("private OS details")
    monkeypatch.setattr(server.os, "scandir", denied)
    with pytest.raises(server.ApiError) as error:
        server.browse_folders(tmp_path)
    assert error.value.status == 400 and "permission" in str(error.value)
    assert "private OS details" not in str(error.value)


def test_browser_selects_project_by_clicking_folders(page, tmp_path):
    project = tmp_path / "Project with spaces 项目"
    project.mkdir()
    (tmp_path / "another-folder").mkdir()
    click(page, "#add-project")
    page.wait_for("Boolean(dialog.querySelector('.folder-entry'))")
    assert page.eval("dialog.getAttribute('aria-label')") == "Open folder"
    assert page.eval("dialog.querySelector('.folder-path input').value") == str(tmp_path)
    # Native typing filters on the server, including names beyond the first listing page.
    click(page, '[aria-label="Filter folders"]')
    page.call("Input.insertText", {"text": "项目"})
    page.wait_for("dialog.querySelectorAll('.folder-entry').length === 1")
    click(page, ".folder-entry")
    page.wait_for("dialog.querySelector('.folder-path input').value === " + json.dumps(str(project)))
    assert "No subfolders" in page.eval("dialog.querySelector('.folder-status').textContent")
    click(page, ".folder-shortcuts button:first-child")
    page.wait_for("[...dialog.querySelectorAll('.folder-entry')].some(b => b.textContent.includes('项目'))")
    page.eval("[...dialog.querySelectorAll('.folder-entry')].find(b => b.textContent.includes('项目')).click()")
    page.wait_for("!dialog.querySelector('.row .ink').disabled")
    click(page, ".folder-picker .row .ink")
    page.wait_for("!dialog.open && view.cwd === " + json.dumps(str(project)))
    assert page.eval("view.session") is None
    assert page.eval("view.overview.projects.some(p => p.path === " + json.dumps(str(project)) + ")")
    assert not session.all_sessions()


def test_browser_folder_picker_manual_path_error_recovery_and_mobile(page, tmp_path):
    click(page, "#add-project")
    page.wait_for("!dialog.querySelector('.row .ink').disabled")
    for width in [1440, 390, 320]:
        page.set_viewport(width, 700)
        assert page.eval("dialog.scrollWidth === dialog.clientWidth && dialog.getBoundingClientRect().left >= 0")
    page.eval("dialog.querySelector('.folder-path input').value = " + json.dumps(str(tmp_path / "missing")) +
              "; dialog.querySelector('.folder-path').requestSubmit()")
    page.wait_for("dialog.querySelector('.folder-status').textContent.includes('cannot be opened')")
    assert page.eval("dialog.querySelector('.row .ink').disabled")
    click(page, ".folder-shortcuts button:first-child")
    page.wait_for("!dialog.querySelector('.row .ink').disabled")
    assert page.eval("dialog.querySelector('.folder-path input').value") == str(tmp_path.parent)
    click(page, ".folder-picker .row button:first-child")
    page.wait_for("!dialog.open")
    assert page.eval("view.cwd") == str(tmp_path)


def test_browser_late_folder_results_do_not_replace_new_dialog(page, tmp_path):
    hold_requests(page, "path.startsWith('/api/folders?')")
    click(page, "#add-project")
    page.wait_for("held.length === 1")
    assert page.eval("dialog.querySelector('.row .ink').disabled")
    key(page, "Escape")
    page.wait_for("!dialog.open")
    page.eval("void confirmDialog('Another dialog', 'Keep this question', 'OK'); held[0].resume()")
    page.wait_for("dialog.open && dialog.textContent.includes('Another dialog')")
    assert page.eval("dialog.querySelector('.folder-entry')") is None
    assert page.eval("view.cwd") == str(tmp_path)


def test_browser_folder_navigation_ignores_out_of_order_results(page, tmp_path):
    hold_requests(page, "path.startsWith('/api/folders?')")
    click(page, "#add-project")
    page.wait_for("held.length === 1")
    page.eval("dialog.querySelector('.folder-path input').value = 'newer'; "
              "dialog.querySelector('.folder-path').requestSubmit()")
    page.wait_for("held.length === 2")
    data = {"path": str(tmp_path / "newer"), "parent": str(tmp_path), "home": str(tmp_path),
            "roots": [tmp_path.anchor], "folders": [], "truncated": False}
    page.eval("held[1].resolve(" + json.dumps(data) + ")")
    page.wait_for("!dialog.querySelector('.row .ink').disabled")
    page.eval("held[0].resume()")
    page.wait_for("dialog.querySelector('.folder-path input').value === " + json.dumps(data["path"]))
    assert page.eval("dialog.querySelector('.row .ink').disabled") is False
    click(page, ".folder-picker .row button:first-child")
    page.wait_for("!dialog.open")
    assert page.eval("view.cwd") == str(tmp_path)
