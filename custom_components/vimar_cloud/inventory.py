"""Inventory helpers shared by discovery reconciliation and unit tests.

Only devices owned by this config entry are eligible for cleanup.
The gateway and the energy-manager virtual device have non-numeric identifiers
and are deliberately excluded.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def device_belongs_to_entry(device: Any, entry_id: str) -> bool:
    """Return True when the device registry entry belongs to this config entry.

    Home Assistant 2026.11 gives each device a single ``config_entry_id`` and
    deprecates ``config_entries``; older releases only provide the latter.
    """
    owner = getattr(device, "config_entry_id", None)
    if owner is not None:
        return owner == entry_id
    return set(getattr(device, "config_entries", ()) or ()) == {entry_id}


def stale_device_ids(
    registered_devices: Iterable[Any],
    *,
    entry_id: str,
    discovered_idsfs: Iterable[int],
    domain: str = "vimar_cloud",
) -> list[str]:
    """Find orphaned physical devices without touching unrelated entries."""
    present = set(discovered_idsfs)
    prefix = f"{entry_id}_"
    stale: list[str] = []

    for device in registered_devices:
        if not device_belongs_to_entry(device, entry_id):
            continue
        for identifier_domain, identifier in device.identifiers:
            if identifier_domain != domain or not identifier.startswith(prefix):
                continue
            suffix = identifier[len(prefix):]
            if suffix.isascii() and suffix.isdecimal() and int(suffix) not in present:
                stale.append(device.id)
                break

    return sorted(set(stale))


def is_conservative_cleanup(stale_count: int, registered_count: int) -> bool:
    """Allow at most two removals and no more than 10% of registered devices.

    Protect against accidentally treating a cloud-side partial inventory
    as a deletion event. Bulk removals require explicit manual inspection.
    """
    return (
        0 < stale_count <= 2
        and registered_count > 0
        and stale_count * 10 <= registered_count
    )


def stale_issue_id(entry_id: str) -> str:
    """Repairs issue id for the stale devices of one config entry."""
    return f"stale_devices_{entry_id}"


def format_device_list(names: Iterable[str | None], limit: int = 20) -> str:
    """Markdown bullet list of device names for the Repairs dialog.

    Names are sorted case-insensitively; missing names become "?". Beyond
    ``limit`` entries the rest is summarised as "… (+N)" so the dialog stays short.
    """
    clean = sorted(((name or "").strip() or "?" for name in names), key=str.casefold)
    lines = [f"- {name}" for name in clean[:limit]]
    if len(clean) > limit:
        lines.append(f"- … (+{len(clean) - limit})")
    return "\n".join(lines)
