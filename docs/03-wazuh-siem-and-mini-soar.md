# Phase 3 — Wazuh v4.14.11 SIEM, Custom MITRE ATT&CK Rules & n8n Mini-SOAR

## Architecture
- **SIEM Engine:** Official **Wazuh `v4.14.11` Single-Node** (`wazuh.manager`, `wazuh.indexer` OpenSearch, `wazuh.dashboard`) with generated internal TLS certificates (`generate-indexer-certs.yml`) running on Docker Desktop (WSL2, tuned to ~2.2 GB total RAM).
- **Log Ingestion:** Agentless Remote Syslog (`UDP/514`) streaming live from both `CCR1-MASTER` and `CCR2-BACKUP`.
- **Detection Engineering:** Custom **PCRE2 XML Decoders** ([mikrotik_decoders.xml](../configs/wazuh/mikrotik_decoders.xml)) + **MITRE ATT&CK Correlation Rules** ([mikrotik_rules.xml](../configs/wazuh/mikrotik_rules.xml)).
- **Mini-SOAR Automation:** Standalone **`soar-n8n`** container integrated directly with `wazuh-integratord` via a zero-dependency Python webhook integrator ([custom-n8n.py](../configs/wazuh/custom-n8n.py)), forwarding `Level >= 7` MikroTik alerts to Telegram ([wazuh-mini-soar-telegram.json](../configs/soar/wazuh-mini-soar-telegram.json)).

## Step-by-Step Deployment Guide (Docker Desktop WSL2 + Wazuh v4.14.11 + n8n)
1. **Tune WSL2 Memory & Kernel Map Count (Windows Host):**
   - Set `memory=6GB` and `swap=2GB` in `%USERPROFILE%\.wslconfig`.
   - Raise `vm.max_map_count` for OpenSearch inside Docker Desktop WSL2:
     ```powershell
     wsl -d docker-desktop -u root sysctl -w vm.max_map_count=262144
     ```
2. **Deploy Wazuh v4.14.11 Single-Node Stack:**
   ```powershell
   git clone https://github.com/wazuh/wazuh-docker.git -b v4.14.11
   cd wazuh-docker\single-node
   docker compose -f generate-indexer-certs.yml run --rm generator
   ```
   - Edit `docker-compose.yml`:
     - Map API port safely to `127.0.0.1:55443:55000` (avoids Windows Hyper-V excluded port `55000`).
     - Expose `514:514/udp` on `wazuh.manager` for MikroTik syslog.
     - Mount `./config/wazuh_cluster/mikrotik_decoders.xml` and `mikrotik_rules.xml`.
     - Add `soar-n8n` service (`docker.n8n.io/n8nio/n8n:latest`) mapped to `127.0.0.1:5679:5678`.
   - Start the stack and verify OpenSearch cluster health:
     ```powershell
     docker compose up -d
     curl.exe -sk -u admin:<WAZUH_INDEXER_PASSWORD> "https://localhost:9200/_cluster/health?pretty"
     ```
3. **Enable Remote Syslog & Validate Custom PCRE2 Rules:**
   - Merge [`configs/wazuh/ossec-syslog-integration.conf`](../configs/wazuh/ossec-syslog-integration.conf) into `/var/ossec/etc/ossec.conf` inside `wazuh.manager`.
   - Copy [`configs/wazuh/custom-n8n.py`](../configs/wazuh/custom-n8n.py) to `/var/ossec/integrations/custom-n8n` (`chmod 750`, `chown root:wazuh`).
   - Validate syntax & test decoders before restarting:
     ```bash
     docker exec single-node-wazuh.manager-1 /var/ossec/bin/wazuh-analysisd -t
     docker exec -i single-node-wazuh.manager-1 /var/ossec/bin/wazuh-logtest
     docker exec single-node-wazuh.manager-1 /var/ossec/bin/wazuh-control restart
     ```
4. **Configure n8n Mini-SOAR (`http://127.0.0.1:5679`):**
   - Open `http://127.0.0.1:5679`, import [`configs/soar/wazuh-mini-soar-telegram.json`](../configs/soar/wazuh-mini-soar-telegram.json), attach your Telegram Bot credential & Chat ID, and activate the workflow.

## Custom Detection Matrix (MikroTik RouterOS v7)

| Rule ID | Level | Trigger Condition | MITRE ATT&CK | Tactic |
| :--- | :--- | :--- | :--- | :--- |
| `100101` | `5` *(tuned from `7`)* | `LAB-BLOCK-CORP` (RFC1918 upstream egress attempt) | `T1046`, `T1018` | Discovery |
| `100102` | `5` | `LAB-EGRESS-DROP` (non-allowlisted outbound port) | `T1046`, `T1571` | Discovery, Command & Control |
| `100103` | `3` | `WAN-DROP` (unsolicited inbound packet on `ether1`) | — | Perimeter |
| `100104` | `8` | VRRP failover transition (`now BACKUP` / `now MASTER`) | — | High Availability |
| `100105` | `9` | Netwatch `WAN DOWN` event | — | High Availability |
| `100110` | `6` | Single MikroTik authentication failure (`ssh`/`winbox`) | `T1110.001` | Credential Access |
| `100111` | `10` | **Correlation:** 5+ `100110` failures in 60s (`same_source_ip`) | **`T1110`** | **Credential Access (Brute Force)** |
| `100113` | `3` | **FP Suppression:** Routine Windows `UDP/53` DNS fallback to RFC1918 | — | Alert Fatigue Tuning |
| `100114` | `9` | **Correlation:** 8+ non-DNS `LAB-BLOCK-CORP` hits in 60s (`same_source_ip`) | **`T1046`, `T1018`** | **Sustained Lateral Probing** |

## Production Hardening Blueprint (Real-World Enterprise Deployment)
Deploying Wazuh SIEM + SOAR in a **real production enterprise** requires high availability, encrypted log transport, compliance retention, and hardened webhook security:

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **SIEM Architecture** | Single-Node Docker (`1×` Manager, `1×` Indexer) | **Multi-Node HA Cluster**: `3×` Wazuh Indexer nodes (quorum) + `2×` Wazuh Manager nodes (Master/Worker) behind an HAProxy/Nginx load balancer |
| **Syslog Transport** | Plaintext `UDP/514` inside isolated `VLAN 10` | Deploy a local **rsyslog / syslog-ng TLS collector (`TCP/6514`, mTLS)** on the management segment so network logs cannot be sniffed or spoofed in transit |
| **Identity & Access** | Local `admin` account + self-signed TLS certs | Replace self-signed certs with **Enterprise PKI / Internal CA**, integrate **SAML/OIDC SSO (Azure AD/Okta/Keycloak)**, and enforce least-privilege **RBAC** (Tier-1 Read-Only vs Tier-3 Admin) |
| **Log Retention & Compliance** | Local Docker volume (ephemeral lab) | Configure OpenSearch **Index State Management (ISM)**: Hot (`30d` NVMe) → Warm (`90d`) → Cold/S3 Glacier (`1–5 years`) with **WORM / Object Lock** for ISO 27001 / UU PDP audit compliance |
| **SOAR Webhook Security** | HTTP `http://soar-n8n:5678` on internal Docker bridge | Terminate **HTTPS (TLS 1.3)**, require **HMAC-SHA256 / Bearer Token** verification on incoming webhooks, store API keys/Telegram tokens in **HashiCorp Vault / Secrets Manager**, and back n8n with **PostgreSQL + Queue Mode (Redis)** |
| **Alert Fatigue Governance** | Custom XML suppression (`100113` / `100114`) | Enforce formal **Detection Tuning SLAs**, deduplication/throttling windows, and bi-weekly False Positive reviews tracked in a SIEM ticketing queue |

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
