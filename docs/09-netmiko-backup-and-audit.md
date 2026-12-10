# Phase 9 — Automated Router Config Backup & Compliance Audit (Netmiko)

## Objective
Automate daily MikroTik RouterOS configuration backups (`/export terse show-sensitive=no`), line-by-line configuration drift detection (`unified_diff`), and `/ip service` security compliance auditing over SSH using **Python Netmiko** ([`scripts/netmiko_backup_audit.py`](../scripts/netmiko_backup_audit.py)).

## Prerequisites
- Python **3.10+** installed
- Reachable MikroTik RouterOS routers on SSH (`TCP/22`) from your management workstation (`10.10.10.50`)
- An SSH keypair (`ssh-keygen -t ed25519` or RSA) or dedicated read-only SSH credentials

## Why Netmiko Alongside REST API / MKTXP?
- **REST API / MKTXP (Phases 5 & 7):** Ideal for real-time JSON telemetry and automated IP blocking on modern API-capable routers.
- **Netmiko (SSH CLI):** Essential for **multi-vendor environments** (Cisco, Juniper, Fortinet, legacy switches without REST APIs) and full **text-based configuration export + drift diffing**.

---

## Step-by-Step Deployment & Execution Guide

### Step 1 — Install Netmiko & PyYAML
```bash
pip install netmiko pyyaml
```

### Step 2 — Create a Least-Privilege Backup User & Import SSH Key on MikroTik
Run these commands in **WinBox → New Terminal** on **both** `CCR1-MASTER` (`10.10.10.2`) and `CCR2-BACKUP` (`10.10.10.3`):
1. Upload your public key (e.g., `id_ed25519.pub` or `id_rsa.pub`) to the router's **Files** list via WinBox drag-and-drop or `scp`.
2. Create the read-only SSH backup user and import the key:
   ```routeros
   /user group add name=backup-ro-group policy=read,ssh
   /user add name=backup-ro group=backup-ro-group address=10.10.10.50/32
   /user ssh-keys import public-key-file=id_rsa.pub user=backup-ro
   /ip service set ssh disabled=no address=10.10.10.0/24
   ```

### Step 3 — Prepare Local Inventory
Copy [`configs/netmiko/inventory.example.yml`](../configs/netmiko/inventory.example.yml) to a local `inventory.yml` (outside Git). Credentials are resolved from environment variables (`NETMIKO_USER`, `NETMIKO_PASS`, `NETMIKO_KEY_FILE`) — never hardcoded in YAML.

### Step 4 — Run Offline Verification (`--dry-run`)
Test inventory parsing, diff calculation, and compliance checks without touching live routers:
```powershell
python scripts/netmiko_backup_audit.py --inventory configs/netmiko/inventory.example.yml --backup-dir .\backups --dry-run
```
**Expected Output:**
```text
=== CCR1-MASTER (10.10.10.2) ===
Backup : ...\backups\CCR1-MASTER_20261210-131930.rsc
Drift  : Initial baseline backup (no prior file).
  - telnet   (port 23  ): PASS (Disabled)
  - ftp      (port 21  ): PASS (Disabled)
  - www      (port 80  ): WARN (Enabled w/ ACL)
  - ssh      (port 22  ): PASS (Scoped ACL)
  - api      (port 8728): WARN (Enabled w/ ACL)
  - winbox   (port 8291): PASS (Scoped ACL)
```

### Step 5 — Run Live SSH Backup & Compliance Audit
```powershell
$env:NETMIKO_USER = "backup-ro"
$env:NETMIKO_KEY_FILE = "$HOME\.ssh\id_rsa"
python scripts/netmiko_backup_audit.py --inventory configs/netmiko/inventory.example.yml --backup-dir .\backups
```
*(To test with password authentication instead, set `$env:NETMIKO_PASS = "<PASSWORD>"` and leave `NETMIKO_KEY_FILE` unset.)*

---

## Troubleshooting
- **`NetmikoAuthenticationException: Authentication failed`:** Verify the SSH public key was imported to the exact username (`backup-ro`), `/ip service ssh` allows `10.10.10.50/32`, and `/ip ssh set strong-crypto=yes` matches your key algorithm.
- **`NetmikoTimeoutException`:** Confirm `TCP/22` is reachable (`Test-NetConnection 10.10.10.2 -Port 22`) and not blocked by router `chain=input` firewall rules.

## Production Hardening Blueprint (Real-World Enterprise Deployment)

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **SSH Authentication** | Env var password or RSA/Ed25519 key | Enforce **Ed25519 SSH Key-Only** (`strong-crypto=yes`) with passphrase/agent; disable password SSH |
| **Account Privilege** | `backup-ro` (`read,ssh`) | Dedicated Read-Only backup account (`read,ssh`, adding `sensitive` only if encrypted secret export is required) |
| **Encrypted Backups** | `/export terse show-sensitive=no` | Push backups to an **encrypted private Git repo (Oxidized/GitLab)** or **S3/Vault** with AES-256 at rest |
| **Network Isolation** | `10.10.10.0/24` LAN | Restrict SSH (`TCP/22`) strictly to an **OOB Management Bastion / Ansible Runner IP** via `/ip service address=` |
| **Drift Alerting** | CLI stdout diff summary | Trigger automated **Telegram / Slack / Jira alerts** whenever unexpected config drift or `FAIL (Enabled Open)` findings occur |
