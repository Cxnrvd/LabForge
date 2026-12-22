"""Read-only host metrics for the dashboard."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from labforge_core.services import (
    docker_runtime,
    hostenv,
    hostmetrics,
    lab_gateway,
    preflight,
    provider_check,
)

router = APIRouter(prefix="/host", tags=["host"])


@router.get("/metrics")
def host_metrics() -> dict[str, Any]:
    """CPU, memory and workspace-disk usage plus container/VM engine versions."""
    return {**hostmetrics.sample(), "engine": hostmetrics.engine()}


@router.get("/storage")
def host_storage() -> dict[str, Any]:
    """The disks that matter: where lab folders go and where Docker keeps images and Windows disks."""
    return hostmetrics.storage()


@router.get("/usb-devices")
def host_usb_devices() -> dict[str, Any]:
    """USB devices VirtualBox can pass through to a VM on this host.

    Read-only enumeration (``VBoxManage list usbhost``) for the Launch
    dialog's device picker — e.g. selecting a USB wifi adapter for a
    ``usb_vendor_id``/``usb_product_id`` node field. Does not claim, open,
    or configure any device; empty list if VirtualBox isn't installed.
    """
    return {"devices": hostenv.usb_devices()}


@router.get("/preflight")
def host_preflight(
    windows_guests: Annotated[int, Query(ge=0, le=20, description="Windows guests in the lab about to be built")] = 0,
    memory_mb: Annotated[int | None, Query(ge=0, le=1_000_000, description="Total container memory the lab asks for")] = None,
    recheck: Annotated[bool, Query(description="Forget cached probe results (KVM)")] = False,
) -> dict[str, Any]:
    """Is this computer ready to run a Docker lab? Each problem comes with the exact fix."""
    if recheck:
        preflight.reset_cache()
        hostmetrics._reset_cache()
        docker_runtime.reset_cache()
    return preflight.run(windows_guests=windows_guests, memory_needed_mb=memory_mb)


@router.post("/enable-kvm")
def host_enable_kvm() -> dict[str, Any]:
    """Try to load the KVM kernel modules inside Docker Desktop's VM, then say whether it worked."""
    return preflight.enable_kvm()


@router.get("/providers")
def host_providers(
    recheck: Annotated[bool, Query(description="Probe again instead of using the cached answer")] = False,
) -> dict[str, Any]:
    """Which providers work here and, for the ones that do not, the reason and the fix."""
    if recheck:
        hostenv.reset_vm_status_cache()
        docker_runtime.reset_cache()
    return {"providers": provider_check.providers()}


@router.get("/addresses")
def host_addresses() -> dict[str, Any]:
    """This computer's network addresses, so a VM can be pointed at the right one."""
    return {"addresses": lab_gateway.host_addresses()}
