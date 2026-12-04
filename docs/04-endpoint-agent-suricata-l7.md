# Phase 4 — Ubuntu Endpoint Agent, `auditd`, Real-Time FIM & Suricata 7 L7 IDS

## Architecture
- **Target / Sensor VM:** `ubuntu-target-61` (`Ubuntu 24.04.5 LTS`, `10.10.10.61/24`, VirtualBox Bridged on `VLAN 10 LANLAB`, promiscuous mode enabled, 2 GB RAM / 2 vCPU).
- **Wazuh Agent (`v4.14.11`):** Enrolled over `TCP 1514/1515` (host Windows Firewall tightly scoped to `RemoteAddress 10.10.10.0/24`) to `wazuh.manager` (`10.10.10.50`).
- **Host Telemetry (`auditd` + `syscheck`):**
  - Kernel `execve` syscall auditing (`Rule 80792`) + identity/sudo file watches via [`soc-audit.rules`](../configs/auditd/soc-audit.rules).
  - Real-time File Integrity Monitoring (`realtime="yes" report_changes="yes"`) on `/opt/soc-test`.
- **Network L7 Telemetry (`Suricata 7.0.3`):**
  - Running `af-packet` on `enp0s3` with **Emerging Threats Open (`53,598` active rules)** + custom L7 web/scanner rules ([`local-soc.rules`](../configs/suricata/local-soc.rules)).
  - Structured JSON output (`/var/log/suricata/eve.json`) ingested by `wazuh-agent` and elevated into high-severity **MITRE ATT&CK** detections (`100201`–`100203`) via [`suricata_soc_rules.xml`](../configs/wazuh/suricata_soc_rules.xml) + forwarded to **n8n Mini-SOAR** (`<group>mikrotik,suricata</group>`).

## Verified Detection Matrix (Intra-VLAN `10.10.10.50 → 10.10.10.61`)

| Layer | Rule ID | Level | Trigger Event | MITRE ATT&CK | Tactic |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Suricata L7** | `100201` | `10` | HTTP URI `UNION SELECT` SQL Injection attempt (`SID 9000001`) | `T1190` | Initial Access |
| **Suricata L7** | `100202` | `10` | HTTP URI `../../../../etc/passwd` Path Traversal (`SID 9000002`) | `T1190`, `T1083` | Initial Access, Discovery |
| **Suricata L7** | `100203` | `8` | Scanner User-Agent `sqlmap/1.8.2` recon (`SID 9000003`) | `T1595.002` | Reconnaissance |
| **ET Open** | `86601` | `3` | `ET INFO Python SimpleHTTP ServerBanner` (`SID 2034636`) | — | Network Anomaly |
| **Wazuh FIM** | `554` / `550` | `5` / `7` | Real-time creation & tampering of `/opt/soc-test/app-config.env` | `T1565.001` | Impact (Stored Data Manipulation) |
| **Kernel `auditd`** | `80792` | `3` | Real-time `execve` binary execution trace (`sudo`, `bash`, etc.) | — | Execution Telemetry |

## Real-World Engineering Notes
1. **OS Compatibility Choice (`Ubuntu 24.04.5 LTS`):** Verified official Wazuh `4.14.11` package & vulnerability feed support for `24.04` (vs untested `26.04`), ensuring clean `suricata-update` and `wazuh-agent` deployment without dependency drift.
2. **Host Firewall Scoping:** Because the Windows host Ethernet interface is categorized as `Public`, added a narrow inbound rule allowing `TCP 1514,1515` **strictly from `10.10.10.0/24`** rather than weakening global firewall profiles.
3. **Strict Intra-VLAN Containment:** All HTTP L7 simulations ran exclusively between `10.10.10.50` and an ephemeral `10.10.10.61:8080` listener inside `VLAN 10`, with **zero packets** leaving upstream.

## Verification Evidence
- **Active Endpoint Summary (`ID 001` — `ubuntu-target-61`):**
  ![Wazuh Active Endpoint](../evidence/screenshots/09-wazuh-endpoints-active.png)
- **Suricata L7 IDS Alerts (`Rule 100201` SQLi, `100202` LFI, `100203` Recon, `86601` ET Open):**
  ![Suricata L7 Alerts](../evidence/screenshots/10-wazuh-suricata-l7-alerts.png)
- **Real-Time File Integrity Monitoring (`syscheck` Rules `554` & `550`):**
  ![Wazuh FIM Events](../evidence/screenshots/11b-wazuh-fim-events.png)
- **MITRE ATT&CK Coverage (`ubuntu-target-61` L7 + Endpoint Tactics):**
  ![Wazuh Endpoint MITRE ATT&CK](../evidence/screenshots/12-wazuh-mitre-endpoint-l7.png)
