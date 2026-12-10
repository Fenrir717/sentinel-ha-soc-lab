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

## Step-by-Step Deployment Guide (VirtualBox VM + Wazuh Agent + Suricata 7 + VirusTotal AR)

### Step 1 — Provision VM & Open Host Firewall (Windows Host)
```powershell
# Allow Wazuh Agent enrollment/telemetry strictly from VLAN 10 lab subnet (Run as Admin)
New-NetFirewallRule -DisplayName "Wazuh Agent Lab (TCP 1514-1515)" -Direction Inbound -Protocol TCP -LocalPort 1514,1515 -RemoteAddress 10.10.10.0/24 -Action Allow -Profile Any

# Create VirtualBox VM bridged directly to VLAN 10 NIC with promiscuous mode enabled
VBoxManage createvm --name "ubuntu-target-61" --ostype Ubuntu_64 --register
VBoxManage modifyvm "ubuntu-target-61" --memory 2048 --cpus 2 --nic1 bridged --bridgeadapter1 "Lenovo USB Ethernet" --nictype1 virtio --nicpromisc1 allow-vms
```
- Install **Ubuntu Server 24.04.5 LTS** with static IP **`10.10.10.61/24`**, Gateway **`10.10.10.1`**, DNS **`1.1.1.1,8.8.8.8`**, and **OpenSSH Server** enabled.

### Step 2 — Install Wazuh Agent, `auditd`, & Suricata 7.0.3 (Inside `ubuntu-target-61`)
```bash
sudo apt-get update && sudo apt-get install -y curl gnupg jq auditd audispd-plugins suricata

# Install & enroll Wazuh Agent v4.14.11
curl -s https://packages.wazuh.com/key/GPG-KEY-WAZUH | sudo gpg --no-default-keyring --keyring gnupg-ring:/usr/share/keyrings/wazuh.gpg --import
sudo chmod 644 /usr/share/keyrings/wazuh.gpg
echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" | sudo tee /etc/apt/sources.list.d/wazuh.list
sudo apt-get update
sudo WAZUH_MANAGER="10.10.10.50" WAZUH_AGENT_NAME="ubuntu-target-61" apt-get install -y wazuh-agent=4.14.11-1
sudo systemctl enable --now auditd wazuh-agent
```

### Step 3 — Configure `auditd`, Suricata L7, FIM & Active Response (`ubuntu-target-61`)
```bash
# 1. Load kernel auditd rules
sudo cp soc-audit.rules /etc/audit/rules.d/soc-audit.rules && sudo augenrules --load

# 2. Point Suricata HOME_NET to 10.10.10.0/24 & af-packet to enp0s3, then build ET Open + custom rules
sudo cp local-soc.rules /etc/suricata/rules/local-soc.rules
sudo suricata-update --local /etc/suricata/rules/local-soc.rules
sudo suricata -T -c /etc/suricata/suricata.yaml -S /etc/suricata/rules/local-soc.rules
sudo systemctl enable --now suricata

# 3. Install scope-guarded Active Response script for VirusTotal auto-delete
sudo cp remove-threat.sh /var/ossec/active-response/bin/remove-threat.sh
sudo chmod 750 /var/ossec/active-response/bin/remove-threat.sh
sudo chown root:wazuh /var/ossec/active-response/bin/remove-threat.sh
```
- Merge [`configs/wazuh/agent-ossec-snippet.conf`](../configs/wazuh/agent-ossec-snippet.conf) into `/var/ossec/etc/ossec.conf` on `ubuntu-target-61` and run `sudo systemctl restart wazuh-agent`.

### Step 4 — Enable VirusTotal API, Custom Suricata MITRE Rules & Alert Tuning (Wazuh Manager)
- Deploy [`configs/wazuh/suricata_soc_rules.xml`](../configs/wazuh/suricata_soc_rules.xml) and [`configs/wazuh/virustotal-active-response-snippet.conf`](../configs/wazuh/virustotal-active-response-snippet.conf) (inserting your local VirusTotal API key) on `wazuh.manager`, validate with `wazuh-analysisd -t`, and restart via `wazuh-control restart`.

### Step 5 — Safe Intra-VLAN Verification Commands (`10.10.10.50 → 10.10.10.61`)
```bash
# A. Trigger VirusTotal + Active Response auto-delete with harmless EICAR test string (on VM)
printf '%s\n' 'X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' | sudo tee /opt/soc-test/eicar-vt-soar-test.com >/dev/null

# B. Start ephemeral HTTP listener strictly bound to VLAN 10 (on VM), then test OWASP Top 10 from 10.10.10.50
python3 -m http.server 8080 --bind 10.10.10.61
curl -s "http://10.10.10.61:8080/login?id=1%20UNION%20SELECT%20username,password%20FROM%20users"
curl -s --path-as-is "http://10.10.10.61:8080/download?file=../../../../etc/passwd"
curl -s -A "sqlmap/1.8.2" "http://10.10.10.61:8080/admin"
curl -s "http://10.10.10.61:8080/search?q=%3Cscript%3Ealert(1)%3C/script%3E"
curl -s "http://10.10.10.61:8080/ping?host=127.0.0.1%3Bcat%20/etc/passwd"
curl -s "http://10.10.10.61:8080/fetch?url=http://169.254.169.254/latest/meta-data/"
```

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

## Production Hardening Blueprint (Real-World Enterprise Deployment)
Deploying endpoint telemetry (`wazuh-agent`, `auditd`, FIM), Suricata L7 IDS, and Threat-Intel Active Response in a **real production enterprise** requires forensic preservation, out-of-band sensor isolation, and privacy-safe threat intelligence:

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **Suricata IDS Placement** | Installed directly on `ubuntu-target-61` (`enp0s3`) | Deploy dedicated **out-of-band NIDS sensors** fed by a **Network TAP or Switch SPAN/Mirror Port** (management NIC separate from sniffing NIC) so a compromised host cannot kill or blind the IDS |
| **Agent Enrollment & Tamper Protection** | Standard TCP `1514/1515` enrollment | Enforce **Agent Enrollment Passwords / Client TLS Certificates (`authd` mTLS)**, disable remote command execution unless signed, and protect `/var/ossec` with **FIM + immutable `auditd` (`-e 2`)** |
| **Threat Intel & Privacy** | VirusTotal Public API (4 req/min) on `syscheck` | Use **hash-only (SHA-256) lookups** (never auto-upload proprietary company files to public VT); integrate enterprise **MISP / OpenCTI / VT Enterprise** with caching to avoid API rate limits |
| **Active Response Forensics** | Immediate `rm -f` via `remove-threat.sh` (scoped to `/opt/soc-test`) | Move detected files to a **chmod `000` Quarantine Vault** (`mv` + record SHA-256/timestamps) instead of permanent deletion to preserve **Digital Forensics Chain of Custody** |
| **Rule Lifecycle & Tuning** | ET Open + 7 custom rules (`local-soc.rules`) | Use **ET Pro / Snort Subscriber** rulesets, automate nightly `suricata-update` with staged dry-run validation (`suricata -T`), and tune noisy web-app false positives via `threshold.conf` |
| **Kernel `auditd` Hardening** | Standard `soc-audit.rules` | Append **`-e 2` (immutable mode)** at the end of `audit.rules` so attackers with root cannot unload audit rules without a full system reboot, and forward logs off-box immediately |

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
