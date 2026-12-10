# Phase 9 — Automated Router Config Backup & Compliance Audit (Netmiko)

## Objective
Automate daily MikroTik RouterOS configuration backups (`/export terse show-sensitive=no`), configuration drift detection (`unified_diff`), and `/ip service` security compliance auditing across multiple routers over SSH using **Python Netmiko** ([`scripts/netmiko_backup_audit.py`](../scripts/netmiko_backup_audit.py)).

## Why Netmiko Alongside REST API / MKTXP?
- **REST API / MKTXP (Phases 5 & 7):** Ideal for real-time JSON telemetry and automated IP blocking on modern API-capable routers.
- **Netmiko (SSH CLI):** Essential for **multi-vendor environments** (Cisco, Juniper, Fortinet, legacy switches without REST APIs) and full **text-based configuration export + drift diffing**.

## Step-by-Step Deployment & Execution Guide

1. **Install Netmiko & PyYAML:**
   ```bash
   pip install netmiko pyyaml
   ```
2. **Prepare Sanitized Inventory:**
   - Copy [`configs/netmiko/inventory.example.yml`](../configs/netmiko/inventory.example.yml) to a local `inventory.yml` (outside Git).
   - Provide credentials via environment variables (`NETMIKO_USER`, `NETMIKO_PASS`, or `NETMIKO_KEY_FILE`) — never hardcode passwords in YAML or Python.
3. **Run Offline Verification (`--dry-run`):**
   ```powershell
   python scripts/netmiko_backup_audit.py --inventory configs/netmiko/inventory.example.yml --backup-dir .\backups --dry-run
   ```
4. **Run Live SSH Backup & Compliance Audit (`CCR1-MASTER` & `CCR2-BACKUP`):**
   ```powershell
   $env:NETMIKO_USER = "backup-ro"
   $env:NETMIKO_KEY_FILE = "$HOME\.ssh\id_ed25519"
   python scripts/netmiko_backup_audit.py --inventory configs/netmiko/inventory.example.yml --backup-dir .\backups
   ```
   - Outputs timestamped `.rsc` backups, detects line-by-line configuration drift against the previous snapshot, and flags any insecure services (`telnet`, `ftp`, unencrypted `www`/`api`).

## Production Hardening Blueprint (Real-World Enterprise Deployment)

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **SSH Authentication** | Env var password or SSH key | Enforce **Ed25519 SSH Key-Only** authentication (`strong-crypto=yes`) with passphrase/agent; disable password SSH |
| **Account Privilege** | Standard admin / test user | Create a dedicated **Read-Only Backup Account** (`policy=read,ssh,sensitive` only if encrypted backups are required; otherwise `read,ssh`) |
| **Encrypted Backups** | `/export terse show-sensitive=no` | Store backups in an **encrypted private Git repo (Oxidized/GitLab)** or **S3/Vault** with AES-256 encryption at rest |
| **Network Isolation** | `10.10.10.0/24` LAN | Restrict SSH (`TCP/22`) strictly to an **OOB Management Bastion / Ansible Runner IP** via `/ip service address=` and firewall input ACLs |
| **Drift Alerting** | CLI stdout diff summary | Trigger automated **Telegram / Slack / Jira notifications** whenever unexpected config drift or `FAIL (Enabled Open)` service findings appear |
