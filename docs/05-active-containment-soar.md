# Phase 5 — Automated Active Containment (Wazuh → n8n → Dual MikroTik CCR1009 REST API)

## Architecture: Layer-7/Auth Detection → Synchronized Layer-3 Enforcement
Rather than introducing an inline IPS single point of failure in the data plane, Phase 5 implements **SOAR-orchestrated dynamic Layer-3 containment** across **both** HA routers simultaneously (`CCR1-MASTER` & `CCR2-BACKUP`), ensuring blocked attackers cannot bypass containment during a VRRP failover:

```text
[ Wazuh SIEM (10.10.10.50) ] ──(Level >= 9 High-Confidence Alert)──► [ n8n Mini-SOAR (:5679) ]
                                                                             │
                                                      ┌──────────────────────┴──────────────────────┐
                                                      ▼                                             ▼
                                     [ Anti-Lockout Allowlist Check ]                [ Telegram SOC Alert ]
                                     (Never block .1, .2, .3, .50)
                                                      │
                                        ┌─────────────┴─────────────┐
                                        ▼                           ▼
                         [ CCR1-MASTER (10.10.10.2) ] [ CCR2-BACKUP (10.10.10.3) ]
                         PUT /rest/ip/firewall/address-list (SOC-BLACKLIST, 10m)
                                        │                           │
                                        └─────────────┬─────────────┘
                                                      ▼
                                   [ Telegram Active Containment Confirmation ]
```

## Production Safety Guardrails
1. **Least-Privilege API Account:** Dedicated `soar-api` account with `soar-group` (`read,write,api,rest-api` — no `full` / `sensitive` privileges) locked to `address=10.10.10.50/32`.
2. **High-Confidence Trigger Scope:** Auto-blocking only fires on confirmed `Level >= 9` rules with a valid IPv4 `srcip`: `100111` (SSH/WinBox Brute-Force), `100114` (Sustained RFC1918 Probing), and `100201–100206` (Suricata OWASP Top 10).
3. **Anti-Lockout Allowlist:** Hardcoded infrastructure protection (`10.10.10.1`, `10.10.10.2`, `10.10.10.3`, `10.10.10.50`, `127.0.0.1`) prevents accidental self-lockout.
4. **Auto-Expiring Containment (`timeout=00:10:00`):** Every dynamic `SOC-BLACKLIST` entry expires automatically after 10 minutes.

## Step-by-Step Deployment Guide
1. **Configure Both MikroTik Routers (`CCR1` & `CCR2`):**
   - Apply [`configs/mikrotik/soar-active-containment.rsc`](../configs/mikrotik/soar-active-containment.rsc) in WinBox Terminal on **both** `10.10.10.2` and `10.10.10.3`.
2. **Verify REST API Access from SIEM Host (`10.10.10.50`):**
   ```powershell
   curl.exe -s -u "soar-api:<SOAR_API_PASSWORD>" "http://10.10.10.2/rest/system/identity"
   curl.exe -s -u "soar-api:<SOAR_API_PASSWORD>" "http://10.10.10.3/rest/system/identity"
   ```
3. **Deploy Active Containment Branch in n8n (`http://127.0.0.1:5679`):**
   - Import the sanitized workflow [`configs/soar/wazuh-mini-soar-active-containment.json`](../configs/soar/wazuh-mini-soar-active-containment.json), insert your local `soar-api` password and Telegram credentials, and publish the workflow (`n8n publish:workflow`).

## Live Hardware Verification Output (`2026-12-07 14:12:20 WIB`)
Triggered a `Rule 100111` (Level 10 — MITRE `T1110` Brute Force) alert for simulated attacker `10.10.10.99`, followed by an anti-lockout guardrail test targeting admin IP `10.10.10.50`:

```json
// CCR1-MASTER (10.10.10.2) — GET /rest/ip/firewall/address-list?list=SOC-BLACKLIST
[
  {
    ".id": "*8",
    "address": "10.10.10.99",
    "comment": "SOAR Auto-Block Rule 100111 (T1110)",
    "creation-time": "2026-12-07 14:12:20",
    "disabled": "false",
    "dynamic": "true",
    "list": "SOC-BLACKLIST",
    "timeout": "9m58s"
  }
]

// CCR2-BACKUP (10.10.10.3) — GET /rest/ip/firewall/address-list?list=SOC-BLACKLIST
[
  {
    ".id": "*8",
    "address": "10.10.10.99",
    "comment": "SOAR Auto-Block Rule 100111 (T1110)",
    "creation-time": "2026-12-07 14:12:20",
    "disabled": "false",
    "dynamic": "true",
    "list": "SOC-BLACKLIST",
    "timeout": "9m58s"
  }
]

// Anti-Lockout Guardrail Verification (10.10.10.50) -> [] (100% protected)
```

## Verification Evidence
- **Live Telegram SOAR — Guardrail Protection (`10.10.10.50` ignored) + Dual-CCR1009 Layer-3 Auto-Block (`10.10.10.99` `BLOCKED (201)` on CCR1 & CCR2):**
  ![Telegram SOAR Active Containment](../evidence/screenshots/16-telegram-soar-active-containment.png)
