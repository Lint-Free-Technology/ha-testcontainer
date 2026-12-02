"""Exercise scenario identities against a real Home Assistant and browser."""
from __future__ import annotations

import pytest

import ha_testcontainer.pytest_plugin as plugin
from ha_testcontainer.visual.scenario_runner import run_interactions


def _current_user(client):
    response = client._ws_call({"id": 1, "type": "auth/current_user"})
    assert response["success"] is True
    return response["result"]


def _users(ha):
    response = ha._ws_call({"id": 1, "type": "config/auth/list"})
    assert response["success"] is True
    return response["result"]


def _browser_user(page):
    return page.evaluate('''async () => {
        const token = JSON.parse(localStorage.getItem("hassTokens")).access_token;
        const url = new URL("/api/websocket", location.href);
        url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
        const ws = new WebSocket(url);
        return await new Promise((resolve, reject) => {
            ws.onerror = () => reject(new Error("WebSocket connection failed"));
            ws.onmessage = event => {
                const message = JSON.parse(event.data);
                if (message.type === "auth_required") ws.send(JSON.stringify({type: "auth", access_token: token}));
                else if (message.type === "auth_ok") ws.send(JSON.stringify({id: 1, type: "auth/current_user"}));
                else if (message.type === "result") { ws.close(); resolve(message); }
                else if (message.type === "auth_invalid") reject(new Error("Browser token rejected"));
            };
        });
    }''')


def test_scenario_user_and_admin_overrides(ha, ha_scenario_page, ha_user_client):
    user_client = ha_user_client()
    user_id = _current_user(user_client)["id"]
    admin_id = _current_user(ha)["id"]
    assert user_id != admin_id
    user = next(user for user in _users(ha) if user["id"] == user_id)
    assert "system-admin" not in user["group_ids"]

    scenario = {
        "user": "user",
        "setup": [{"type": "websocket_request", "user": "admin",
                   "command": {"type": "config/auth/list"}}],
        "interactions": [
            {"type": "websocket_request", "command": {"type": "config/auth/list"},
             "expect": {"success": False, "error_code": "unauthorized",
                        "fields": {"error.code": "unauthorized"}}},
            {"type": "websocket_request", "user": "admin",
             "command": {"type": "config/auth/list"}, "expect": {"success": True}},
        ],
    }
    with ha_scenario_page(scenario) as page:
        browser_response = _browser_user(page)
        assert browser_response["success"] is True
        assert browser_response["result"]["id"] == user_id
        run_interactions(page, scenario, ha=ha, key="setup")
        run_interactions(page, scenario, ha=ha)

    default_scenario = {"interactions": [{"type": "websocket_request",
                                          "command": {"type": "config/auth/list"}}]}
    with ha_scenario_page(default_scenario) as page:
        # The shared admin page may not have navigated yet.
        page.goto(ha.get_url())
        assert _browser_user(page)["result"]["id"] == admin_id
        run_interactions(page, default_scenario, ha=ha)


def test_supplied_user_and_temporary_cleanup(ha, monkeypatch):
    monkeypatch.delenv("HA_USER_USERNAME", raising=False)
    monkeypatch.delenv("HA_USER_TOKEN", raising=False)
    temporary = plugin.ha_user_client.__wrapped__(ha)
    get_temporary = next(temporary)
    try:
        client = get_temporary()
        user_id = _current_user(client)["id"]
        user = next(user for user in _users(ha) if user["id"] == user_id)
        monkeypatch.setenv("HA_USER_USERNAME", user["username"])
        monkeypatch.setenv("HA_USER_TOKEN", client.get_token())
        supplied = plugin.ha_user_client.__wrapped__(ha)
        get_supplied = next(supplied)
        try:
            assert _current_user(get_supplied())["id"] == user_id
        finally:
            with pytest.raises(StopIteration):
                next(supplied)
        assert any(user["id"] == user_id for user in _users(ha))
    finally:
        with pytest.raises(StopIteration):
            next(temporary)
    assert all(user["id"] != user_id for user in _users(ha))


def test_temporary_user_cleanup_when_setup_fails(ha, monkeypatch):
    monkeypatch.delenv("HA_USER_USERNAME", raising=False)
    monkeypatch.delenv("HA_USER_TOKEN", raising=False)
    before = {user["id"] for user in _users(ha)}
    def fail_login(_):
        raise RuntimeError("simulated login failure")
    monkeypatch.setattr(plugin.HATestContainer, "_password_login", fail_login)
    temporary = plugin.ha_user_client.__wrapped__(ha)
    get_user = next(temporary)
    try:
        with pytest.raises(RuntimeError, match="simulated login failure"):
            get_user()
        assert len({user["id"] for user in _users(ha)} - before) == 1
    finally:
        with pytest.raises(StopIteration):
            next(temporary)
    assert {user["id"] for user in _users(ha)} == before


def test_temporary_user_cleanup_after_scenario_setup_failure(ha, ha_page, browser, monkeypatch):
    monkeypatch.delenv("HA_USER_USERNAME", raising=False)
    monkeypatch.delenv("HA_USER_TOKEN", raising=False)
    before = {user["id"] for user in _users(ha)}
    temporary = plugin.ha_user_client.__wrapped__(ha)
    get_user = next(temporary)
    open_page = plugin.ha_scenario_page.__wrapped__(ha_page, ha, get_user, browser)
    scenario = {"user": "user", "setup": [{"type": "websocket_request", "user": "admin",
                 "command": {"type": "invalid/no_such_command"}}]}
    try:
        with pytest.raises(AssertionError, match="Websocket success"):
            with open_page(scenario) as page:
                run_interactions(page, scenario, ha=ha, key="setup")
        assert len({user["id"] for user in _users(ha)} - before) == 1
    finally:
        with pytest.raises(StopIteration):
            next(temporary)
    assert {user["id"] for user in _users(ha)} == before
