"""Unit tests for the pytest plugin helpers — no network or Docker required."""

from __future__ import annotations

from unittest.mock import MagicMock

import ha_testcontainer.pytest_plugin as plugin


class TestDashboardExistenceCheck:
    def test_detects_existing_dashboard(self):
        ha = MagicMock()
        ha._ws_call.return_value = {
            "success": True,
            "result": {
                "dashboards": [
                    {"url_path": "ha-tests"},
                    {"url_path": "other"},
                ]
            },
        }

        assert plugin._dashboard_url_path_exists(ha, "ha-tests") is True
        ha._ws_call.assert_called_once_with({"id": 1, "type": "lovelace/dashboards/list"})

    def test_missing_dashboard_returns_false(self):
        ha = MagicMock()
        ha._ws_call.return_value = {"success": True, "result": {"dashboards": []}}

        assert plugin._dashboard_url_path_exists(ha, "ha-tests") is False


class TestCreateDashboard:
    def test_skips_create_when_dashboard_already_exists(self, monkeypatch):
        ha = MagicMock()
        monkeypatch.setattr(plugin, "_dashboard_url_path_exists", lambda _ha, _url_path: True)

        plugin._create_dashboard(ha, "ha-tests", "Lovelace Tests")

        ha._ws_call.assert_not_called()

    def test_creates_dashboard_when_missing(self, monkeypatch):
        ha = MagicMock()
        monkeypatch.setattr(plugin, "_dashboard_url_path_exists", lambda _ha, _url_path: False)
        ha._ws_call.return_value = {"success": True, "result": None}

        plugin._create_dashboard(ha, "ha-tests", "Lovelace Tests")

        ha._ws_call.assert_called_once_with(
            {
                "id": 1,
                "type": "lovelace/dashboards/create",
                "url_path": "ha-tests",
                "title": "Lovelace Tests",
                "show_in_sidebar": False,
                "require_admin": False,
            }
        )


def test_scenario_page_preserves_admin_and_isolates_user(monkeypatch):
    admin_page, ha, browser = MagicMock(), MagicMock(), MagicMock()
    client = MagicMock()
    client.get_token.return_value = "user-token"
    get_user = MagicMock(return_value=client)
    inject = MagicMock()
    monkeypatch.setattr(plugin, "inject_ha_token", inject)
    open_page = plugin.ha_scenario_page.__wrapped__(admin_page, ha, get_user, browser)

    admin_scenario = {}
    with open_page(admin_scenario) as page:
        assert page is admin_page
        assert admin_scenario["_resolve_user"]("admin") is ha
    get_user.assert_not_called()
    assert "_resolve_user" not in admin_scenario

    user_scenario = {"user": "user"}
    with open_page(user_scenario) as page:
        assert page is browser.new_context.return_value.new_page.return_value
        inject.assert_called_once_with(page, ha.get_url(), "user-token")
        assert user_scenario["_resolve_user"]("admin") is ha
    browser.new_context.return_value.close.assert_called_once()
    assert "_resolve_user" not in user_scenario


def test_user_client_is_lazy_reused_and_removed(monkeypatch):
    ha = MagicMock()
    ha.get_url.return_value = "http://ha.test"
    ha._ws_call.side_effect = [
        {"success": True, "result": {"user": {"id": "test-id"}}},
        {"success": True},
        {"success": True},
    ]
    monkeypatch.setattr(plugin.HATestContainer, "_password_login", lambda self: "test-token")
    fixture = plugin.ha_user_client.__wrapped__(ha)
    get_user = next(fixture)
    ha._ws_call.assert_not_called()
    client = get_user()
    assert get_user() is client
    assert client.get_token() == "test-token"
    assert ha._ws_call.call_args_list[0].args[0]["group_ids"] == ["system-users"]
    try:
        next(fixture)
    except StopIteration:
        pass
    assert ha._ws_call.call_args_list[-1].args[0] == {
        "id": 1, "type": "config/auth/delete", "user_id": "test-id"
    }


def test_supplied_user_is_validated_and_not_deleted(monkeypatch):
    monkeypatch.setenv("HA_USER_USERNAME", "viewer")
    monkeypatch.setenv("HA_USER_TOKEN", "viewer-token")
    ha = MagicMock()
    ha.get_url.return_value = "http://ha.test"
    ha._ws_call.return_value = {"success": True, "result": [{
        "id": "viewer-id", "username": "viewer", "is_active": True,
        "is_owner": False, "group_ids": ["system-users"],
    }]}
    ws_call = MagicMock(return_value={"success": True, "result": {"id": "viewer-id"}})
    monkeypatch.setattr(plugin._ExternalHA, "_ws_call", ws_call)
    fixture = plugin.ha_user_client.__wrapped__(ha)
    get_user = next(fixture)
    assert get_user().get_token() == "viewer-token"
    assert get_user().get_token() == "viewer-token"
    ws_call.assert_called_once_with({"id": 1, "type": "auth/current_user"})
    ha._ws_call.assert_called_once_with({"id": 1, "type": "config/auth/list"})
    try:
        next(fixture)
    except StopIteration:
        pass
    ha._ws_call.assert_called_once()


def test_supplied_user_requires_both_environment_values(monkeypatch):
    monkeypatch.setenv("HA_USER_USERNAME", "viewer")
    monkeypatch.delenv("HA_USER_TOKEN", raising=False)
    fixture = plugin.ha_user_client.__wrapped__(MagicMock())
    get_user = next(fixture)
    import pytest
    with pytest.raises(ValueError, match="Set both"):
        get_user()
    fixture.close()


def test_supplied_user_rejects_admin_or_mismatched_identity(monkeypatch):
    import pytest
    monkeypatch.setenv("HA_USER_USERNAME", "viewer")
    monkeypatch.setenv("HA_USER_TOKEN", "viewer-token")
    monkeypatch.setattr(plugin._ExternalHA, "_ws_call", lambda *args: {
        "success": True, "result": {"id": "viewer-id"}
    })
    ha = MagicMock()
    user = {"id": "viewer-id", "username": "other", "is_active": True,
            "is_owner": False, "group_ids": ["system-users"]}
    ha._ws_call.return_value = {"success": True, "result": [user]}
    fixture = plugin.ha_user_client.__wrapped__(ha)
    get_user = next(fixture)
    with pytest.raises(ValueError, match="does not match"):
        get_user()
    user.update(username="viewer", group_ids=["system-admin"])
    with pytest.raises(ValueError, match="non-admin"):
        get_user()
    fixture.close()
