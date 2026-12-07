"""Repairs: conferma manuale della rimozione dei dispositivi eliminati in VIEW."""
import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import custom_components.vimar_cloud as integ
from custom_components.vimar_cloud import repairs
from custom_components.vimar_cloud.api import VimarCloudClient
from custom_components.vimar_cloud.const import DOMAIN

ENTRY = SimpleNamespace(entry_id="e1", title="Casa")


def _device(device_id, suffix, name=None):
    return SimpleNamespace(
        id=device_id, name=name or device_id, name_by_user=None, config_entry_id="e1",
        identifiers={(DOMAIN, f"e1_{suffix}" if suffix is not None else "e1")},
    )


class Home:
    """Registro finto: 1 gateway + N dispositivi fisici d1..dN (idsf 1..N)."""

    def __init__(self, monkeypatch, count, discovered, complete=True, loaded=True, entry=True):
        self.devices = [_device("gateway", None)] + [
            _device(f"d{i}", i, f"Dispositivo {i}") for i in range(1, count + 1)
        ]
        self.dev_reg = MagicMock()
        self.dev_reg.async_get.side_effect = lambda device_id: next(
            (d for d in self.devices if d.id == device_id), None
        )
        self.dev_reg.async_remove_device.side_effect = self._remove
        self.ent_reg = MagicMock()
        self.issues = MagicMock()
        monkeypatch.setattr(integ.dr, "async_get", lambda hass: self.dev_reg)
        monkeypatch.setattr(integ.dr, "async_entries_for_config_entry", lambda reg, eid: list(self.devices))
        monkeypatch.setattr(integ.er, "async_get", lambda hass: self.ent_reg)
        monkeypatch.setattr(
            integ.er, "async_entries_for_config_entry",
            lambda reg, eid: [SimpleNamespace(entity_id=f"light.{d.id}", device_id=d.id) for d in self.devices],
        )
        monkeypatch.setattr(repairs.ir, "async_delete_issue", self.issues.delete)

        self.client = VimarCloudClient("u", "p", "duid", "")
        self.client.discovery_complete = complete
        for idsf in discovered:
            self.client.devices[idsf] = {"idsf": idsf, "device_type": "light"}
        config_entries = MagicMock()
        config_entries.async_get_entry.side_effect = lambda eid: ENTRY if entry and eid == "e1" else None
        self.hass = SimpleNamespace(
            data={DOMAIN: {"e1": self.client} if loaded else {}},
            config_entries=config_entries,
        )

    def _remove(self, device_id):
        self.devices = [d for d in self.devices if d.id != device_id]

    def flow(self):
        flow = asyncio.run(repairs.async_create_fix_flow(self.hass, "stale_devices_e1", {"entry_id": "e1"}))
        flow.hass = self.hass
        flow.flow_id = "f1"
        flow.handler = DOMAIN
        return flow

    def removed(self):
        return [c.args[0] for c in self.dev_reg.async_remove_device.call_args_list]


def test_form_lists_the_stale_devices(monkeypatch):
    home = Home(monkeypatch, 20, set(range(1, 18)))
    result = asyncio.run(home.flow().async_step_init())
    assert result["type"] == "form"
    assert result["step_id"] == "confirm"
    placeholders = result["description_placeholders"]
    assert placeholders["count"] == "3"
    assert placeholders["title"] == "Casa"
    assert placeholders["devices"] == "- Dispositivo 18\n- Dispositivo 19\n- Dispositivo 20"
    assert home.removed() == []


def test_confirm_removes_devices_and_closes_issue(monkeypatch):
    home = Home(monkeypatch, 20, set(range(1, 18)))
    flow = home.flow()
    asyncio.run(flow.async_step_init())
    result = asyncio.run(flow.async_step_confirm({}))
    assert result["type"] == "create_entry"
    assert sorted(home.removed()) == ["d18", "d19", "d20"]
    assert "gateway" not in home.removed()
    home.issues.delete.assert_called_once_with(home.hass, DOMAIN, "stale_devices_e1")


def test_device_back_before_confirm_is_kept(monkeypatch):
    home = Home(monkeypatch, 20, set(range(1, 18)))
    flow = home.flow()
    asyncio.run(flow.async_step_init())
    home.client.devices[19] = {"idsf": 19, "device_type": "light"}
    asyncio.run(flow.async_step_confirm({}))
    assert sorted(home.removed()) == ["d18", "d20"]


def test_device_gone_after_dialog_opened_is_not_removed_unseen(monkeypatch):
    home = Home(monkeypatch, 20, set(range(1, 18)))
    flow = home.flow()
    asyncio.run(flow.async_step_init())
    del home.client.devices[5]
    asyncio.run(flow.async_step_confirm({}))
    assert sorted(home.removed()) == ["d18", "d19", "d20"]
    home.issues.delete.assert_not_called()


def test_nothing_stale_closes_issue_without_form(monkeypatch):
    home = Home(monkeypatch, 20, set(range(1, 21)))
    result = asyncio.run(home.flow().async_step_init())
    assert result["type"] == "create_entry"
    assert home.removed() == []
    home.issues.delete.assert_called_once()


def test_aborts_without_complete_discovery(monkeypatch):
    for kwargs in ({"complete": False}, {"loaded": False}):
        home = Home(monkeypatch, 20, set(range(1, 18)), **kwargs)
        result = asyncio.run(home.flow().async_step_init())
        assert result["type"] == "abort"
        assert result["reason"] == "not_ready"
        assert home.removed() == []


def test_aborts_when_entry_is_gone(monkeypatch):
    home = Home(monkeypatch, 20, set(range(1, 18)), entry=False)
    result = asyncio.run(home.flow().async_step_init())
    assert result["type"] == "abort"
    assert result["reason"] == "entry_missing"
    home.issues.delete.assert_called_once()
