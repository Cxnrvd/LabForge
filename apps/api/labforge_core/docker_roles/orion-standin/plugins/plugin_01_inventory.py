"""Benign Orion plugin: inventories hostnames for the dashboard. Ships with the image."""

from __future__ import annotations


def register() -> None:
    # A real Orion plugin would enumerate monitored hosts via SNMP. This stand-in just prints
    # one line so the student can see the plugin loader worked at startup.
    print("[plugin_01_inventory] hostname inventory plugin ready")
