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
| **VirusTotal + AR** | `87105` → `553` | `12` → `7` | EICAR test file (`62` VT engines malicious) → **Auto-Deleted** by [`remove-threat.sh`](../configs/wazuh/remove-threat.sh) | `T1203` | Execution / Auto-Remediation |
| **Suricata L7** | `100201` | `10` | **OWASP A03:** HTTP SQL Injection (`UNION SELECT`, `SID 9000001`) | `T1190` | Initial Access |
| **Suricata L7** | `100202` | `10` | **OWASP A01:** Path Traversal / LFI (`../../../../etc/passwd`, `SID 9000002`) | `T1190`, `T1083` | Initial Access, Discovery |
| **Suricata L7** | `100203` | `8` | **Recon:** Automated vulnerability scanner (`sqlmap/1.8.2`, `SID 9000003`) | `T1595.002` | Reconnaissance |
| **Suricata L7** | `100204` | `9` | **OWASP A03:** Cross-Site Scripting / XSS (`<script>alert(1)</script>`, `SID 9000004`) | `T1059.007`, `T1190` | Execution, Initial Access |
| **Suricata L7** | `100205` | `10` | **OWASP A03:** OS Command Injection (`;cat /etc/passwd`, `SID 9000005`) | `T1059.004`, `T1190` | Execution, Initial Access |
| **Suricata L7** | `100206` | `9` | **OWASP A10:** SSRF Cloud Metadata Probe (`169.254.169.254`, `SID 9000006`) | `T1552.005`, `T1190` | Credential Access |
| **Suricata L7** | `100207` | `8` | **Recon:** Rapid TCP Port Scan (`24` ports SYN burst, `SID 9000007`) | `T1046` | Discovery |
| **ET Open** | `86601` | `3` | `ET INFO Python SimpleHTTP ServerBanner` (`SID 2034636`) | — | Network Anomaly |
| **Wazuh FIM** | `554` / `550` | `5` / `7` | Real-time creation & tampering of `/opt/soc-test/app-config.env` | `T1565.001` | Impact (Stored Data Manipulation) |
| **Kernel `auditd`** | `80792` | `3` | Real-time `execve` binary execution trace (`sudo`, `bash`, etc.) | — | Execution Telemetry |

## Real-World Engineering & Alert Fatigue Tuning Notes
1. **OS Compatibility Choice (`Ubuntu 24.04.5 LTS`):** Verified official Wazuh `4.14.11` package & vulnerability feed support for `24.04` (vs untested `26.04`), ensuring clean `suricata-update` and `wazuh-agent` deployment without dependency drift.
2. **Host Firewall Scoping:** Because the Windows host Ethernet interface is categorized as `Public`, added a narrow inbound rule allowing `TCP 1514,1515` **strictly from `10.10.10.0/24`** rather than weakening global firewall profiles.
3. **Alert Fatigue / False Positive Tuning (`Rule 100101` → `100113` / `100114`):** Routine Windows DNS fallback queries (`UDP/53`) hitting `LAB-BLOCK-CORP` caused Telegram alert fatigue when `100101` was Level 7. Tuned `100101` to Level 5, added `100113` (Level 3) to suppress routine `UDP/53` DNS noise, and added correlation `100114` (Level 9, `8+` non-DNS blocks in `60s`) so Telegram only pages on real lateral probing.
4. **Automated Threat Remediation (VirusTotal + Active Response):** Enabled Wazuh's native VirusTotal integration on `syscheck` events ([`virustotal-active-response-snippet.conf`](../configs/wazuh/virustotal-active-response-snippet.conf)) paired with a scope-guarded [`remove-threat.sh`](../configs/wazuh/remove-threat.sh). Dropping the harmless **EICAR** test string triggered `Rule 87105` (`62` VT engines malicious, Level 12) and automatically deleted the file in `< 10s` (`Rule 553`).
5. **Suricata 7 PCRE Delimiter Fix:** Escaped literal `;` as `\x3b` inside `sid:9000005` (`OS Command Injection`) and validated cleanly via `suricata -T -S local-soc.rules`.

## Verification Evidence
- **Active Endpoint Summary (`ID 001` — `ubuntu-target-61`):**
  ![Wazuh Active Endpoint](../evidence/screenshots/09-wazuh-endpoints-active.png)
- **VirusTotal API + Active Response Auto-Delete (`Rule 554` Added → `Rule 87105` Lvl 12 `62 engines` → `Rule 553` Auto-Deleted):**
  ![Wazuh VirusTotal Auto-Delete](../evidence/screenshots/13-wazuh-virustotal-autodelete.png)
- **OWASP Top 10 & Rapid TCP Port Scan Detections (`100203`–`100207`):**
  ![Wazuh OWASP Top 10 and Port Scan](../evidence/screenshots/14-wazuh-owasp-top10-portscan.png)
- **Suricata L7 IDS Initial Detections (`100201` SQLi, `100202` LFI, `100203` Recon, `86601` ET Open):**
  ![Suricata L7 Alerts](../evidence/screenshots/10-wazuh-suricata-l7-alerts.png)
- **Real-Time File Integrity Monitoring (`syscheck` Rules `554` & `550`):**
  ![Wazuh FIM Events](../evidence/screenshots/11b-wazuh-fim-events.png)
- **MITRE ATT&CK Coverage (`ubuntu-target-61` L7 + Endpoint Tactics):**
  ![Wazuh Endpoint MITRE ATT&CK](../evidence/screenshots/12-wazuh-mitre-endpoint-l7.png)
- **Live Telegram SOAR Alerts — OWASP Top 10 (`100205` CMDi Lvl 10, `100206` SSRF Lvl 9) & Port Scan (`100207` Lvl 8):**
  ![Telegram SOAR OWASP Alerts](../evidence/screenshots/15a-telegram-soar-owasp-alerts.png)
- **Live Telegram SOAR Critical Alert — VirusTotal `Rule 87105` (Level 12, `62/66 engines`) + Auto-Remediation (`remove-threat.sh`):**
  ![Telegram SOAR VirusTotal Level 12](../evidence/screenshots/15b-telegram-soar-virustotal-level12.png)
