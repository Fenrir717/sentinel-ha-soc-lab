# Sentinel HA-SOC Lab

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Hardware: Dual CCR1009 + LGS328C](https://img.shields.io/badge/Hardware-Dual%20MikroTik%20CCR1009%20%2B%20LGS328C-orange)](docs/02-l3-vrrp-ha-and-zeroleak.md)
[![SIEM: Wazuh v4.14.11](https://img.shields.io/badge/SIEM-Wazuh%20v4.14.11-00A9E5)](docs/03-wazuh-siem-and-mini-soar.md)
[![SOAR: n8n Mini-SOAR](https://img.shields.io/badge/SOAR-n8n%20%E2%86%92%20Telegram-EA4B71)](configs/soar/wazuh-mini-soar-telegram.json)
[![Framework: MITRE ATT&CK](https://img.shields.io/badge/Framework-MITRE%20ATT%26CK-red)](evidence/screenshots/07-wazuh-mitre-attack-dashboard.png)

> **Enterprise-Grade High Availability Network (L2 VLAN Partitioning + Dual MikroTik CCR1009 VRRP), Zero-Leak Egress Containment, Wazuh SIEM (Custom PCRE2 Decoders & MITRE ATT&CK Rules), and n8n Mini-SOAR Alerting — Built & Verified End-to-End on Physical Hardware.**

---

## Executive Summary & Verified Metrics

This project demonstrates a complete, defense-in-depth **Network Security & Blue Team SOC** lab engineered on physical enterprise-class hardware under strict corporate upstream isolation constraints (zero leaked RFC1918 probes, zero rogue L2 broadcasts, and Air-Gap DPI containment):

| Engineering Domain | Implementation | Verified Result |
| :--- | :--- | :--- |
| **L2 Zone Segmentation** | 1× **Linksys LGS328C** partitioned into `VLAN 100` (WAN) & `VLAN 10` (LAN) + PVID + **Ingress Filtering** | 100% L2 broadcast isolation; Port 2 physical fault cleanly migrated to Port 7 |
| **L3 High Availability** | 2× **MikroTik CCR1009** VRRP v3 (`VIP 10.10.10.1/32`, Priority `200` vs `100`) + **Netwatch WAN Tracking** | **~2s failover convergence** (`44/45` pings succeeded, only `1` RTO during hard WAN cut) + auto-preempt recovery |
| **Zero-Leak Containment** | 15 identical firewall filter rules on **both** routers + L2 stealth (`LAN-ONLY`) + **Air-Gap Mode** kill-switch | `100%` drop on RFC1918 egress (`LAB-BLOCK-CORP`) & non-allowlisted ports (`LAB-EGRESS-DROP`) |
| **SIEM & Detection Eng.** | **Wazuh v4.14.11** (Docker Single-Node + TLS) + custom **PCRE2 XML Decoders** & **MITRE ATT&CK Rules** | Real-time `UDP/514` ingestion (`~2.2 GB` RAM) mapping **`T1046`, `T1018`, `T1571`, `T1110`** |
| **Endpoint & Suricata L7** | **`ubuntu-target-61`** (`Ubuntu 24.04.5 LTS`, Bridged `VLAN 10`) + **Wazuh Agent** + **`auditd`** + **Suricata 7.0.3** (`53,598` ET Open + custom rules) | Real-time L7 detection (`SQLi`, `LFI`, `sqlmap` → `T1190`, `T1083`, `T1595.002`) + real-time **FIM (`T1565.001`)** + `execve` audit |
| **Mini-SOAR & Containment** | `wazuh-integratord` (`custom-n8n.py`, `Level >= 8`) → **n8n** → **Telegram** + **Dual MikroTik REST API** (`SOC-BLACKLIST`) | **`< 3s`** alert delivery + synchronized Layer-3 auto-blocking on **both CCR1 & CCR2** (`10m` timeout + anti-lockout guardrail) |
| **Detection-as-Code** | 5 **Sigma HQ YAML** rules validated with `sigma check` (`0` issues) + `pySigma` compilation | Portable queries auto-compiled to **Splunk SPL** & **Elastic/Kibana Lucene** |
| **NOC Observability** | **Grafana + Prometheus + SNMP + Blackbox ICMP + MKTXP** (~300 MB RAM) | **8/8 targets UP**; live Dual CCR1009 bandwidth (`14.0 Mbps` burst), ICMP latency, uptime, `pps` drops, & Telegram Alerting |
| **Automated NOC Reporting** | Python + **Grafana Proxy API** (`Viewer` token) + **n8n Cron/Form** (`Concept A+C`) | Dual PDF modes: **Basic** & **Executive** (`ITIL 4 / ISO 20000-1 / ISO 27001 / NIST 800-61`, `SLA 99.95%`) delivered to Telegram |
| **Netmiko Automation** | Python **Netmiko** SSH CLI backup (`/export terse`) + drift diff + `/ip service` audit | Automated `.rsc` config snapshots, line-by-line drift detection, & SSH hardening audit |

---

## Physical & Logical Architecture

![Sentinel HA-SOC Lab Architecture](topology/ha-1isp-vrrp-soc-architecture.png)

> Editable diagram source: [`topology/ha-1isp-vrrp-soc-architecture.drawio`](topology/ha-1isp-vrrp-soc-architecture.drawio) *(Note: Due to a physical fault on Switch Port 2, `CCR1-MASTER ether1` was cleanly migrated to `Port 7` on `VLAN 100`.)*

```text
                      [ 1× Upstream DHCP Link (Enterprise Perimeter) ]
                                             │
                                          Port 1
             ┌───────────────────────────────┴───────────────────────────────┐
             │      LINKSYS LGS328C — VLAN 100 (WANUPSTREAM, PVID 100)       │
             │         Port 1 (Uplink)  │  Port 7 (CCR1)  │  Port 3 (CCR2)   │
             └──────────────────────────┴────────┬────────┴────────┬─────────┘
               ═════ L2 VLAN WALL (Ingress Filtering: Enabled) ════│═══════
                                         ether1  │                 │  ether1
                                     ┌───────────▼──┐         ┌────▼─────────┐
                                     │ CCR1-MASTER  │         │ CCR2-BACKUP  │
                                     │ 10.10.10.2   │◄─VRRP──►│ 10.10.10.3   │
                                     │ Priority 200 │ VIP .1  │ Priority 100 │
                                     │ + Netwatch   │  (/32)  │ + 15 FW Rules│
                                     └───────────┬──┘         └────┬─────────┘
                                         ether4  │                 │  ether4
             ┌───────────────────────────────────┴────────┬────────┴─────────┐
             │        LINKSYS LGS328C — VLAN 10 (LANLAB, PVID 10)            │
             │          Port 4 (CCR1)   │  Port 5 (CCR2)  │  Port 6 (Host)   │
             └──────────────────────────┴─────────────────┴────────┬─────────┘
                                                                   │
                       ┌───────────────────────────────────────────▼──────────────────────┐
                       │  SIEM & SOAR Host (10.10.10.50/24 — Docker Desktop / WSL2)       │
                       │  • Wazuh v4.14.11 (UDP/514 Syslog + PCRE2 Decoders + MITRE Rules)│
                       │  • n8n Mini-SOAR (Webhook -> Severity Classifier -> Telegram Bot)│
                       └──────────────────────────────────────────────────────────────────┘
```

---

## Live Verification Highlights

### 1. Zero-Leak Firewall Enforcement & Drop Telemetry (`CCR1009`)
![Zero-Leak Firewall Rules](evidence/screenshots/03-ccr1-zero-leak-firewall.png)

### 2. Synchronized VRRP WAN Failover (`16:03:39`) & Auto-Recovery (`16:06:27`)
- **CCR1-MASTER** (Netwatch lowers priority `200 → 50` on WAN down, restores `200` on WAN up):
![CCR1 Failover Recovery](evidence/screenshots/05a-ccr1-vrrp-failover-recovery.png)
- **CCR2-BACKUP** (Takes over `MASTER` at the exact same second `16:03:39`, hands back at `16:06:27` with 15 identical firewall rules active):
![CCR2 Takeover](evidence/screenshots/05b-ccr2-failover-takeover.png)
- Full 45-second timestamped ping log (`44/45` replies, single RTO at `16:03:41`): [`evidence/vrrp-failover-ping-log.txt`](evidence/vrrp-failover-ping-log.txt)

### 3. Wazuh SIEM Detection Engineering (`Rule 100111` — MITRE `T1110` Brute Force)
![Wazuh T1110 Correlation Detail](evidence/screenshots/06b-wazuh-t1110-bruteforce-detail.png)

### 4. MITRE ATT&CK Coverage Dashboard (`T1046`, `T1018`, `T1571`, `T1110`)
![Wazuh MITRE ATT&CK Dashboard](evidence/screenshots/07-wazuh-mitre-attack-dashboard.png)

### 5. Real-Time Mini-SOAR Alerting (`Wazuh → n8n → Telegram`)
![Mini-SOAR Telegram Alert](evidence/screenshots/08-mini-soar-telegram-alert.png)

### 6. Endpoint Agent, VirusTotal Auto-Delete & OWASP Top 10 / Port Scan (`ubuntu-target-61`)
- **Enrolled Linux Endpoint (`ID 001` — `Ubuntu 24.04.5 LTS`):**
![Wazuh Active Endpoint](evidence/screenshots/09-wazuh-endpoints-active.png)
- **VirusTotal API + Wazuh Active Response Auto-Delete (`Rule 554` → `Rule 87105` Level 12 `62 engines` → `Rule 553` Auto-Deleted):**
![Wazuh VirusTotal Auto-Delete](evidence/screenshots/13-wazuh-virustotal-autodelete.png)
- **Suricata 7 L7 IDS — OWASP Top 10 (`SQLi`, `LFI`, `XSS`, `CMDi`, `SSRF`) & Rapid TCP Port Scan (`100201`–`100207`):**
![Wazuh OWASP Top 10 and Port Scan](evidence/screenshots/14-wazuh-owasp-top10-portscan.png)
- **Real-Time File Integrity Monitoring (`syscheck` Rules `554` / `550`):**
![Wazuh FIM Events](evidence/screenshots/11b-wazuh-fim-events.png)
- **Live Telegram SOAR Delivery — OWASP Top 10 (`100205`–`100207`) & Critical Level 12 VirusTotal Auto-Delete (`Rule 87105`, `62/66 engines`):**
![Telegram SOAR VirusTotal Level 12](evidence/screenshots/15b-telegram-soar-virustotal-level12.png)

### 7. Automated Dual-CCR1009 Layer-3 Active Containment (`n8n → MikroTik REST API`)
- **Anti-Lockout Guardrail (`10.10.10.50` protected) + Synchronized `SOC-BLACKLIST` Enforcement (`BLOCKED (201)` on both `CCR1` & `CCR2`):**
![Telegram SOAR Active Containment](evidence/screenshots/16-telegram-soar-active-containment.png)

### 8. NOC Observability — Dual CCR1009 Live Grafana Dashboard (`Prometheus + SNMP + Blackbox + MKTXP`)
- **HA Reachability (`4/4 UP`), CPU/Temp Thresholds, Uptime, & Live Traffic Spike (`14.0 Mbps` Peak):**
![Grafana NOC Overview](evidence/screenshots/17a-grafana-noc-overview.png)
![Grafana NOC Traffic Spike](evidence/screenshots/17b-grafana-noc-traffic-spike.png)

---

## Repository Structure & Detailed Runbooks

| Path | Description |
| :--- | :--- |
| [`docs/01-l2-vlan-segmentation.md`](docs/01-l2-vlan-segmentation.md) | Linksys LGS328C 802.1Q partitioning, PVID, Ingress Filtering, & Port 2→7 fault recovery |
| [`docs/02-l3-vrrp-ha-and-zeroleak.md`](docs/02-l3-vrrp-ha-and-zeroleak.md) | Dual CCR1009 VRRP `/32` design, Netwatch anti-blackhole failover, & L2–L7 Zero-Leak model |
| [`docs/03-wazuh-siem-and-mini-soar.md`](docs/03-wazuh-siem-and-mini-soar.md) | Wazuh v4.14.11 deployment, PCRE2 decoder debugging (`wazuh-logtest`), & n8n Mini-SOAR pipeline |
| [`docs/04-endpoint-agent-suricata-l7.md`](docs/04-endpoint-agent-suricata-l7.md) | Ubuntu 24.04.5 LTS agent enrollment, kernel `auditd`, real-time FIM, & Suricata 7.0.3 L7 IDS |
| [`docs/05-active-containment-soar.md`](docs/05-active-containment-soar.md) | Automated Layer-3 Active Containment (`n8n` → Dual CCR1009 REST API `SOC-BLACKLIST` + anti-lockout) |
| [`docs/06-detection-as-code-sigma.md`](docs/06-detection-as-code-sigma.md) | Sigma HQ YAML catalog (`sigma check`: 0 issues) + `pySigma` compilation to Splunk SPL & Elastic Lucene |
| [`docs/07-noc-observability-grafana.md`](docs/07-noc-observability-grafana.md) | Grafana + Prometheus + SNMP + Blackbox + MKTXP NOC stack, `pps` drops, & Telegram alerting |
| [`docs/08-automated-noc-reporting.md`](docs/08-automated-noc-reporting.md) | Automated NOC PDF Reporting (`Basic` & `Executive` ITIL/ISO/NIST) via Grafana Proxy API & n8n |
| [`docs/09-netmiko-backup-and-audit.md`](docs/09-netmiko-backup-and-audit.md) | Netmiko automated MikroTik config backup, drift detection, & `/ip service` compliance audit |
| [`scripts/`](scripts/) | Python automation tools (`noc_report_generator.py`, `netmiko_backup_audit.py`, & HTML/PDF templates) |
| [`detections/`](detections/) | Vendor-agnostic Sigma YAML rules (`sigma/`) + compiled Splunk SPL & Elastic Lucene outputs |
| [`configs/noc/`](configs/noc/) | Sanitized NOC Docker Compose, Prometheus, Blackbox, MKTXP, Alert rules, n8n reporter, & Grafana dashboards |
| [`configs/netmiko/`](configs/netmiko/) | Sanitized Netmiko SSH router inventory template (`inventory.example.yml`) |
| [`configs/mikrotik/`](configs/mikrotik/) | Sanitized RouterOS v7 configs (`CCR1`, `CCR2`, and `Air-Gap Mode` kill-switch) |
| [`configs/suricata/`](configs/suricata/) | Suricata 7.0.3 `af-packet` VLAN 10 overrides & custom L7 SQLi/LFI/Recon rules |
| [`configs/auditd/`](configs/auditd/) | Linux kernel `execve` & privilege-escalation audit rules (`soc-audit.rules`) |
| [`configs/wazuh/`](configs/wazuh/) | Custom MikroTik & Suricata MITRE ATT&CK XML rules, decoders, agent snippet, & `custom-n8n.py` |
| [`configs/soar/`](configs/soar/) | Ready-to-import `n8n` Mini-SOAR Telegram workflow JSON (zero hardcoded secrets) |
| [`evidence/`](evidence/) | 23 OPSEC-sanitized verification screenshots, 45s failover ping log, & sample Basic/Executive PDF reports |

---

## Roadmap (Complete — All 9 Phases Verified)
- [x] **Phase 1:** Linksys LGS328C 802.1Q VLAN Partitioning + PVID + Ingress Filtering
- [x] **Phase 2:** Dual MikroTik CCR1009 VRRP HA + Netwatch WAN Tracking + 15-Rule Zero-Leak Firewall
- [x] **Phase 3:** Wazuh v4.14.11 SIEM + Custom PCRE2 MikroTik Decoders & MITRE ATT&CK Correlation Rules
- [x] **Phase 3B:** n8n Mini-SOAR Real-Time Telegram Alerting (`Level >= 8`)
- [x] **Phase 4:** Deploy Ubuntu `24.04.5 LTS` Endpoint Agent (`10.10.10.61`), Kernel `auditd`, Real-Time FIM, **Suricata 7.0.3 L7 IDS** (`53,602` ET Open + OWASP Top 10/Port Scan) & **VirusTotal Active Response Auto-Delete**
- [x] **Phase 5:** Automated Active Containment (`n8n` → **Dual MikroTik CCR1009 REST API** `SOC-BLACKLIST`, `10m` auto-expire + anti-lockout guardrail)
- [x] **Phase 6:** Export Sanitized Lab Detections to Multi-SIEM **Sigma HQ Rules** (`pySigma` / `sigma-cli` → **Splunk SPL** & **Elastic Lucene**, `0` validation issues)
- [x] **Phase 7 (NOC Observability):** Real-Time **Grafana + Prometheus + SNMP + Blackbox ICMP + MKTXP** + **4 Proactive Telegram Alert Rules** (incl. VRRP Failover)
- [x] **Phase 8 (NOC Reporting):** Automated **Basic & Executive (`ITIL 4 / ISO 20000-1 / ISO 27001 / NIST 800-61`) PDF Reporting** via Grafana Proxy API (`Concept A`) & **n8n Cron/Form (`Concept C`)**
- [x] **Phase 9 (Network Automation):** **Netmiko** Multi-Router SSH Config Backup, Drift Detection, & `/ip service` Security Compliance Audit

---

## Author
**Muhammad Nur Haqiqi, S.Kom.** — Network & Blue Team / SOC Security Enthusiast
- Portfolio: [fenrir717.github.io](https://fenrir717.github.io)
- GitHub: [@Fenrir717](https://github.com/Fenrir717)
