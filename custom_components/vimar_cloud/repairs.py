"""Repairs for Vimar View Cloud: confirm removal of devices deleted in VIEW."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import issue_registry as ir

from . import find_stale_devices, remove_stale_devices, stale_device_names
from .const import DOMAIN
from .inventory import format_device_list, stale_issue_id


class StaleDevicesRepairFlow(RepairsFlow):
    """Show the devices the cloud no longer reports and remove them on confirm.

    The list is recomputed from the live discovery both when the dialog opens
    and when the user confirms. Only devices that were shown to the user and
    are still missing are removed: one that came back in the meantime is kept,
    and one that disappeared after the dialog opened is not removed unseen.
    """

    def __init__(self, entry_id: str) -> None:
        self._entry_id = entry_id
        self._shown_ids: set[str] = set()

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:
            ir.async_delete_issue(self.hass, DOMAIN, stale_issue_id(self._entry_id))
            return self.async_abort(reason="entry_missing")

        client = self.hass.data.get(DOMAIN, {}).get(self._entry_id)
        if client is None or not client.discovery_complete:
            return self.async_abort(reason="not_ready")

        stale_ids, _ = find_stale_devices(self.hass, entry, set(client.devices))
        if not stale_ids:
            ir.async_delete_issue(self.hass, DOMAIN, stale_issue_id(self._entry_id))
            return self.async_create_entry(data={})

        if user_input is not None and self._shown_ids:
            confirmed = [device_id for device_id in stale_ids if device_id in self._shown_ids]
            remove_stale_devices(self.hass, entry, confirmed)
            if len(confirmed) == len(stale_ids):
                ir.async_delete_issue(self.hass, DOMAIN, stale_issue_id(self._entry_id))
            return self.async_create_entry(data={})

        self._shown_ids = set(stale_ids)

        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders={
                "count": str(len(stale_ids)),
                "title": entry.title,
                "devices": format_device_list(stale_device_names(self.hass, stale_ids)),
            },
        )


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create the fix flow for a Vimar View Cloud Repairs issue."""
    entry_id = str((data or {}).get("entry_id") or issue_id.removeprefix("stale_devices_"))
    return StaleDevicesRepairFlow(entry_id)
