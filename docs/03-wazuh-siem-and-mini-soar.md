# Phase 3 — Wazuh v4.14.11 SIEM, Custom MITRE ATT&CK Rules & n8n Mini-SOAR

## Architecture
- **SIEM Engine:** Official **Wazuh `v4.14.11` Single-Node** (`wazuh.manager`, `wazuh.indexer` OpenSearch, `wazuh.dashboard`) with generated internal TLS certificates (`generate-indexer-certs.yml`) running on Docker Desktop (WSL2, tuned to ~2.2 GB total RAM).
- **Log Ingestion:** Agentless Remote Syslog (`UDP/514`) streaming live from both `CCR1-MASTER` and `CCR2-BACKUP`.
- **Detection Engineering:** Custom **PCRE2 XML Decoders** ([mikrotik_decoders.xml](../configs/wazuh/mikrotik_decoders.xml)) + **MITRE ATT&CK Correlation Rules** ([mikrotik_rules.xml](../configs/wazuh/mikrotik_rules.xml)).
- **Mini-SOAR Automation:** Standalone **`soar-n8n`** container integrated directly with `wazuh-integratord` via a zero-dependency Python webhook integrator ([custom-n8n.py](../configs/wazuh/custom-n8n.py)), forwarding `Level >= 7` MikroTik alerts to Telegram ([wazuh-mini-soar-telegram.json](../configs/soar/wazuh-mini-soar-telegram.json)).

## Custom Detection Matrix (MikroTik RouterOS v7)

| Rule ID | Level | Trigger Condition | MITRE ATT&CK | Tactic |
| :--- | :--- | :--- | :--- | :--- |
| `100101` | `7` | `LAB-BLOCK-CORP` (RFC1918 upstream egress attempt) | `T1046`, `T1018` | Discovery |
| `100102` | `5` | `LAB-EGRESS-DROP` (non-allowlisted outbound port) | `T1046`, `T1571` | Discovery, Command & Control |
| `100103` | `3` | `WAN-DROP` (unsolicited inbound packet on `ether1`) | — | Perimeter |
| `100104` | `8` | VRRP failover transition (`now BACKUP` / `now MASTER`) | — | High Availability |
| `100105` | `9` | Netwatch `WAN DOWN` event | — | High Availability |
| `100110` | `6` | Single MikroTik authentication failure (`ssh`/`winbox`) | `T1110.001` | Credential Access |
| `100111` | `10` | **Correlation:** 5+ `100110` failures in 60s (`same_source_ip`) | **`T1110`** | **Credential Access (Brute Force)** |

## Real-World Troubleshooting Log
1. **OpenSearch Kernel Limit (`vm.max_map_count`):** Default WSL2 `docker-desktop` had `65530` (causing OpenSearch startup risk). Set `vm.max_map_count=262144` via `wsl -d docker-desktop -u root sysctl -w vm.max_map_count=262144`.
2. **Windows Hyper-V Excluded Port `55000`:** Rebound Wazuh API port to localhost-only `127.0.0.1:55443:55000` (eliminating conflict & tightening host exposure).
3. **Wazuh OSSEC Regex vs PCRE2:** Default `osregex` rejected alternation `(MASTER|BACKUP)`. Switched decoder `<prematch>` and `<regex>` definitions to `type="pcre2"`.
4. **Child Decoder Extraction Bug (`100110` → `100111`):** Initial child decoder missed `dstuser`/`srcip` due to `error,critical ` prefix after `system,`. Diagnosed with `/var/ossec/bin/wazuh-logtest`, added explicit `<prematch offset="after_parent">login failure for user </prematch>` + `<regex offset="after_prematch">`, reloaded manager, and verified **Level 10 `Rule 100111` (MITRE `T1110`)** triggered on the 5th failed SSH attempt and fired a live **Telegram Mini-SOAR** alert in `< 3s`.

## Verification Evidence
- ![Wazuh Threat Hunting Triage](../evidence/screenshots/06a-wazuh-mikrotik-triage-events.png)
- ![Wazuh Rule 100111 MITRE T1110 Detail](../evidence/screenshots/06b-wazuh-t1110-bruteforce-detail.png)
- ![Wazuh MITRE ATT&CK Dashboard](../evidence/screenshots/07-wazuh-mitre-attack-dashboard.png)
- ![n8n Mini-SOAR Live Telegram Alert](../evidence/screenshots/08-mini-soar-telegram-alert.png)
