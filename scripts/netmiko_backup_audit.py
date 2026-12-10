#!/usr/bin/env python3
"""Automated MikroTik Config Backup & Security Compliance Auditor via Netmiko.

Connects to routers listed in a YAML inventory using SSH (key-based or env-var
credentials), exports sanitized RouterOS configurations (`/export terse`),
computes config drift against the previous backup, and audits `/ip service`
hardening controls. Supports `--dry-run` for offline verification.
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml

try:
    from netmiko import ConnectHandler
except ImportError:
    ConnectHandler = None  # Handled cleanly in live mode / dry-run

INSECURE_SERVICES = ("telnet", "ftp", "www", "api")

SAMPLE_DRYRUN_SERVICES = """Flags: X - DISABLED, I - INVALID
Columns: NAME, PORT, ADDRESS, CERTIFICATE, VRF
#   NAME     PORT  ADDRESS       CERTIFICATE  VRF
0 X telnet     23                             main
1 X ftp        21                             main
2   www        80  10.10.10.50/32             main
3   ssh        22  10.10.10.0/24              main
4 X www-ssl   443                none         main
5   api      8728  10.10.10.50/32             main
6   winbox   8291  10.10.10.0/24              main
7 X api-ssl  8729                none         main
"""


def audit_ip_services(raw_output: str) -> list[dict[str, str]]:
    """Parse `/ip service print` output and flag unhardened management services."""
    findings: list[dict[str, str]] = []
    for line in raw_output.splitlines():
        m = re.match(r"^\s*\d+\s+(X?)\s*([a-z0-9-]+)\s+(\d+)\s*(.*)$", line.strip())
        if not m:
            continue
        is_disabled = m.group(1) == "X"
        svc_name = m.group(2)
        port = m.group(3)
        rest = m.group(4)

        if svc_name in INSECURE_SERVICES and not is_disabled:
            has_acl = bool(re.search(r"\d+\.\d+\.\d+\.\d+/\d+", rest))
            status = "WARN (Enabled w/ ACL)" if has_acl else "FAIL (Enabled Open)"
            findings.append({"service": svc_name, "port": port, "status": status})
        elif svc_name in INSECURE_SERVICES and is_disabled:
            findings.append({"service": svc_name, "port": port, "status": "PASS (Disabled)"})
        elif svc_name in ("ssh", "winbox", "www-ssl", "api-ssl") and not is_disabled:
            has_acl = bool(re.search(r"\d+\.\d+\.\d+\.\d+/\d+", rest))
            status = "PASS (Scoped ACL)" if has_acl else "WARN (No Source ACL)"
            findings.append({"service": svc_name, "port": port, "status": status})
    return findings


def compute_diff_summary(prev_file: Path | None, new_text: str) -> str:
    """Return a concise unified diff summary compared to the previous backup."""
    if not prev_file or not prev_file.exists():
        return "Initial baseline backup (no prior file)."
    old_lines = prev_file.read_text(encoding="utf-8", errors="replace").splitlines()
    new_lines = new_text.splitlines()
    diff = list(
        difflib.unified_diff(
            old_lines, new_lines, fromfile=prev_file.name, tofile="current", lineterm=""
        )
    )
    if not diff:
        return "No configuration drift detected."
    changed = sum(1 for d in diff if d.startswith(("+", "-")) and not d.startswith(("+++", "---")))
    return f"Drift detected: {changed} changed line(s)."


def run_router_job(
    entry: dict[str, Any], backup_dir: Path, dry_run: bool
) -> dict[str, Any]:
    name = entry["name"]
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    existing = sorted(backup_dir.glob(f"{name}_*.rsc"))
    prev_file = existing[-1] if existing else None

    if dry_run:
        export_text = f"# DRY-RUN EXPORT {name} @ {stamp}\n/system identity set name={name}\n"
        svc_text = SAMPLE_DRYRUN_SERVICES
    else:
        if ConnectHandler is None:
            raise RuntimeError("netmiko is not installed. Run: pip install netmiko")
        user = os.environ.get(entry.get("username_env", "NETMIKO_USER"), "").strip()
        pwd = os.environ.get(entry.get("password_env", "NETMIKO_PASS"), "").strip()
        key_file = os.environ.get(entry.get("key_file_env", "NETMIKO_KEY_FILE"), "").strip()
        if not user:
            raise RuntimeError(f"Missing SSH username env var for {name}")

        conn_params: dict[str, Any] = {
            "device_type": entry.get("device_type", "mikrotik_routeros"),
            "host": entry["host"],
            "port": int(entry.get("port", 22)),
            "username": user,
            "conn_timeout": 10,
        }
        if key_file and Path(key_file).exists():
            conn_params["use_keys"] = True
            conn_params["key_file"] = key_file
        elif pwd:
            conn_params["password"] = pwd
        else:
            raise RuntimeError(f"Provide SSH key or password env var for {name}")

        with ConnectHandler(**conn_params) as conn:
            export_text = conn.send_command("/export terse show-sensitive=no")
            svc_text = conn.send_command("/ip service print")

    out_rsc = backup_dir / f"{name}_{stamp}.rsc"
    out_rsc.write_text(export_text, encoding="utf-8")
    diff_msg = compute_diff_summary(prev_file, export_text)
    findings = audit_ip_services(svc_text)

    return {
        "name": name,
        "host": entry["host"],
        "backup_file": str(out_rsc),
        "diff": diff_msg,
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Netmiko MikroTik Backup & Compliance Auditor")
    parser.add_argument("--inventory", required=True, help="Path to YAML router inventory")
    parser.add_argument("--backup-dir", default="./backups", help="Directory to store .rsc backups")
    parser.add_argument("--dry-run", action="store_true", help="Run parser/diff test without live SSH")
    args = parser.parse_args()

    inv = yaml.safe_load(Path(args.inventory).read_text(encoding="utf-8"))
    routers = inv.get("routers", [])
    backup_dir = Path(args.backup_dir).resolve()
    backup_dir.mkdir(parents=True, exist_ok=True)

    for entry in routers:
        res = run_router_job(entry, backup_dir, args.dry_run)
        print(f"=== {res['name']} ({res['host']}) ===")
        print(f"Backup : {res['backup_file']}")
        print(f"Drift  : {res['diff']}")
        for f in res["findings"]:
            print(f"  - {f['service']:8s} (port {f['port']:4s}): {f['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
