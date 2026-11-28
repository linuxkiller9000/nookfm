"""Linux mount points, removable devices, and safe unmount/eject integration."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class MountDevice:
    name: str
    device: str
    mount_point: Optional[Path]
    fs_type: str
    is_removable: bool
    is_mounted: bool
    is_network: bool
    total_bytes: int = 0
    free_bytes: int = 0
    label: str = ""


_IGNORED_FS = {
    "proc",
    "sysfs",
    "devtmpfs",
    "devpts",
    "tmpfs",
    "cgroup",
    "cgroup2",
    "pstore",
    "securityfs",
    "debugfs",
    "tracefs",
    "hugetlbfs",
    "mqueue",
    "fusectl",
    "configfs",
    "efivarfs",
    "binfmt_misc",
    "autofs",
    "rpc_pipefs",
    "overlay",
    "squashfs",
    "nsfs",
}

_NETWORK_FS = {"cifs", "smb3", "nfs", "nfs4", "sshfs", "fuse.sshfs", "fuse.gvfsd-fuse", "davfs"}


class MountService:
    """Reads /proc/mounts and lsblk to display drives, removable devices, and network mounts."""

    def list_mounts(self) -> list[MountDevice]:
        devices: list[MountDevice] = []
        seen_mounts: set[str] = set()

        # Enrich from lsblk if available
        lsblk_map = self._read_lsblk()

        proc_mounts = Path("/proc/mounts")
        if proc_mounts.is_file():
            try:
                for line in proc_mounts.read_text(encoding="utf-8", errors="replace").splitlines():
                    parts = line.split()
                    if len(parts) < 3:
                        continue
                    dev, mnt_raw, fstype = parts[0], parts[1], parts[2]
                    if fstype in _IGNORED_FS:
                        continue
                    mnt = mnt_raw.replace("\\040", " ")
                    if mnt in seen_mounts:
                        continue
                    if not (
                        mnt == "/"
                        or mnt.startswith("/mnt")
                        or mnt.startswith("/media")
                        or mnt.startswith("/run/media")
                        or mnt.startswith("/home")
                        or fstype in _NETWORK_FS
                    ):
                        continue
                    seen_mounts.add(mnt)
                    mnt_path = Path(mnt)
                    total, free = 0, 0
                    try:
                        usage = shutil.disk_usage(mnt_path)
                        total, free = usage.total, usage.free
                    except OSError:
                        pass

                    info = lsblk_map.get(dev, {})
                    is_net = fstype in _NETWORK_FS
                    is_rem = bool(info.get("rm", False)) or mnt.startswith(("/run/media", "/media"))
                    label = str(info.get("label") or (mnt_path.name or "Root Filesystem"))
                    devices.append(
                        MountDevice(
                            name=label,
                            device=dev,
                            mount_point=mnt_path,
                            fs_type=fstype,
                            is_removable=is_rem,
                            is_mounted=True,
                            is_network=is_net,
                            total_bytes=total,
                            free_bytes=free,
                            label=label,
                        )
                    )
            except OSError:
                pass

        # Also include unmounted removable block devices reported by lsblk
        for dev_path, info in lsblk_map.items():
            if info.get("rm") and not info.get("mountpoint") and info.get("type") == "part":
                label = str(info.get("label") or Path(dev_path).name)
                devices.append(
                    MountDevice(
                        name=label,
                        device=dev_path,
                        mount_point=None,
                        fs_type=str(info.get("fstype") or ""),
                        is_removable=True,
                        is_mounted=False,
                        is_network=False,
                        label=label,
                    )
                )

        # Fallback if container hides /proc/mounts root
        if not devices:
            try:
                usage = shutil.disk_usage("/")
                devices.append(
                    MountDevice(
                        name="Filesystem Root",
                        device="/",
                        mount_point=Path("/"),
                        fs_type="ext4",
                        is_removable=False,
                        is_mounted=True,
                        is_network=False,
                        total_bytes=usage.total,
                        free_bytes=usage.free,
                        label="Filesystem Root",
                    )
                )
            except OSError:
                pass
        return devices

    def _read_lsblk(self) -> dict[str, dict]:
        exe = shutil.which("lsblk")
        if not exe:
            return {}
        try:
            proc = subprocess.run(
                [exe, "-J", "-o", "NAME,PATH,FSTYPE,LABEL,RM,MOUNTPOINT,TYPE"],
                capture_output=True,
                text=True,
                timeout=2.5,
                check=False,
            )
            if proc.returncode != 0:
                return {}
            data = json.loads(proc.stdout)
        except Exception:
            return {}

        result: dict[str, dict] = {}

        def walk(nodes: list[dict]) -> None:
            for node in nodes:
                path = node.get("path") or (f"/dev/{node.get('name')}" if node.get("name") else "")
                if path:
                    result[path] = node
                if node.get("children"):
                    walk(node["children"])

        walk(data.get("blockdevices", []))
        return result

    def mount_device(self, device: MountDevice) -> tuple[bool, str]:
        udisks = shutil.which("udisksctl")
        if udisks and device.device.startswith("/dev/"):
            proc = subprocess.run([udisks, "mount", "-b", device.device], capture_output=True, text=True, check=False)
            return proc.returncode == 0, (proc.stdout or proc.stderr).strip()
        return False, "udisksctl is required to mount unprivileged devices"

    def unmount_device(self, device: MountDevice) -> tuple[bool, str]:
        udisks = shutil.which("udisksctl")
        if udisks and device.device.startswith("/dev/"):
            proc = subprocess.run([udisks, "unmount", "-b", device.device], capture_output=True, text=True, check=False)
            if proc.returncode == 0:
                return True, proc.stdout.strip() or "Unmounted safely"
            return False, proc.stderr.strip() or "Unmount failed"
        gio = shutil.which("gio")
        if gio and device.mount_point is not None:
            proc = subprocess.run([gio, "mount", "-u", str(device.mount_point)], capture_output=True, text=True, check=False)
            if proc.returncode == 0:
                return True, "Unmounted via GIO"
            return False, proc.stderr.strip() or "GIO unmount failed"
        umount = shutil.which("umount")
        if umount and device.mount_point is not None:
            proc = subprocess.run([umount, str(device.mount_point)], capture_output=True, text=True, check=False)
            return proc.returncode == 0, (proc.stdout or proc.stderr).strip()
        return False, "No unmount utility available"
