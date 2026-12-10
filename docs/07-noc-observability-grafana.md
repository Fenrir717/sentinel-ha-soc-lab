# Phase 7 — NOC Network Observability (Grafana + Prometheus + SNMP + Blackbox + MKTXP)

## Objective
Complement the security/log plane (Wazuh SIEM) with a lightweight, multi-vendor **NOC Performance & Availability Observability** stack (~300 MB total RAM) polling real-time metrics from both **MikroTik CCR1009** HA routers (`10.10.10.2` & `10.10.10.3`) and the shared **VRRP Virtual IP (`10.10.10.1`)**.

## Multi-Exporter Architecture
```text
[ CCR1-MASTER (10.10.10.2) & CCR2-BACKUP (10.10.10.3) ]
   ├── SNMPv2c Read-Only (UDP/161, 10.10.10.50/32) ──► SNMP Exporter (:9116) ──┐
   ├── RouterOS API (TCP/8728, 10.10.10.50/32)     ──► MKTXP Exporter (:49090) ─┼──► Prometheus (:9090) ──► Grafana (:3001)
   └── ICMP Probes (VIP .1, .2, .3, 1.1.1.1)       ──► Blackbox Exporter (:9115)┘
```

## Step-by-Step Deployment Guide
1. **Enable Read-Only SNMP & Scoped API on Both MikroTik Routers (`CCR1` & `CCR2`):**
   ```routeros
   /snmp community set [find default=yes] addresses=10.10.10.50/32 read-access=yes write-access=no
   /snmp set enabled=yes trap-version=2
   /ip service set api disabled=no address=10.10.10.50/32
   ```
2. **Deploy the NOC Docker Stack:**
   - Copy [`configs/noc/`](../configs/noc/) files into a local directory, set your `soar-api` password in `mktxp.conf`, and launch:
     ```bash
     docker compose up -d
     ```
   - Verify all **8/8 Prometheus targets** report `health=up` at `http://127.0.0.1:9090/targets`.
3. **Open & Customize Dashboard in Grafana (`http://127.0.0.1:3001`):**
   - Import [`configs/noc/sentinel-ha-noc-dashboard.json`](../configs/noc/sentinel-ha-noc-dashboard.json) (Prometheus datasource auto-provisioned).
   - **How to Add Custom Panels Manually (Step-by-Step):**
     1. Click **Edit** (top-right) → **`+` → Add visualization** → select **Prometheus**.
     2. Switch the query editor toggle from **`Builder`** to **`Code`** (right side of the query bar).
     3. Paste a PromQL query and click **Run queries** (`Shift + Enter`):
        - **Router Uptime (`Stat`):** `mktxp_system_uptime` → Unit: `Time → duration (s)`
        - **Interface Bandwidth (`Time series`):** `rate(mktxp_interface_rx_byte_total{name=~"ether1|ether4|vrrp.*"}[1m]) * 8 / 1e6` → Unit: `Mbps`
        - **Packet Drops & Errors (`Time series`):** `rate(mktxp_interface_rx_drop_total[1m]) + rate(mktxp_interface_tx_drop_total[1m])` → Unit: `packets/sec (pps)` *(recommended over `ops/s` for network interface telemetry)*
        - **ICMP Latency (`Time series`):** `probe_duration_seconds{job="blackbox_icmp"} * 1000` → Unit: `ms`
     4. Expand **`> Options`** below the query box → set **Legend** to `Custom` (e.g., `{{routerboard_name}}` or `{{routerboard_name}} {{name}}`).
     5. For **Enterprise Traffic & Capacity Reports:** in the right sidebar under **Legend → Values**, enable **`Last *`**, **`Mean` (Average)**, and **`Max` (Peak)**; export raw data via **Panel `⋮` → Inspect → Data → Download CSV** or use **Kiosk Mode** (`d` then `k`).
4. **Configure Proactive NOC Alerting → Telegram (`Alerting`):**
   - Deployed 4 Prometheus-backed alert rules ([`configs/noc/grafana-alert-rules.json`](../configs/noc/grafana-alert-rules.json)) to detect availability, VRRP failover, and performance degradation proactively before outages occur:
     | Rule Group | Alert Rule | Condition & Duration | Severity |
     | :--- | :--- | :--- | :--- |
     | `NOC-Availability` | **HA Target or WAN Down (ICMP)** | `probe_success{job="blackbox_icmp"} < 1` for `1m` | `critical` |
     | `NOC-Availability` | **VRRP Failover (CCR2-BACKUP Active)** | `mktxp_interface_running{routerboard_name="CCR2-BACKUP",name="vrrp-lan"} > 0` for `0s` | `critical` |
     | `NOC-Hardware` | **MikroTik CPU Temperature High (> 60 C)** | `mktxp_system_cpu_temperature > 60` for `3m` | `warning` |
     | `NOC-Performance` | **WAN ICMP Latency High (> 50 ms)** | `probe_duration_seconds{job="blackbox_icmp"} * 1000 > 50` for `3m` | `warning` |
   - **Telegram Contact Point & Readable Notification Template:**
     1. Open **Alerting → Contact points → Notification templates → `+ Add notification template`**, name it `noc.telegram.message`, and paste the Go template from [`configs/noc/grafana-telegram-template.json`](../configs/noc/grafana-telegram-template.json) (removes noisy raw labels & silence URLs).
     2. In **Contact points → `+ Create contact point`**, name it `Telegram NOC Alerts` (type `Telegram`), enter your BOT API Token & Chat ID, expand **Optional Telegram settings**, set **Message** to `{{ template "noc.telegram.message" . }}`, and set **Parse mode** to **`None`** *(prevents `400 Bad Request` HTML entity errors)*.
     3. Click **Test → Send test notification**, save, then route **Notification policies → Default policy** to `Telegram NOC Alerts`.

## Production Hardening Blueprint (Real-World Enterprise Deployment)
While the lab uses simplified credentials inside an isolated VLAN (`10.10.10.0/24`), deploying this NOC stack into a **real production enterprise** requires the following security hardening:

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **SNMP Protocol** | `SNMPv2c` (`public`, locked to `10.10.10.50/32`) | Enforce **SNMPv3 (`authPriv`: SHA-256 + AES-128)** with unique per-site credentials; disable SNMPv1/v2c |
| **RouterOS API** | `api` (`TCP/8728`) | Enforce **`api-ssl` (`TCP/8729`, TLS)** with a dedicated **Read-Only** user (`policy=read,api`) — never share write/SOAR credentials with monitoring |
| **Network Plane** | Shared lab VLAN (`10.10.10.0/24`) | Place Prometheus/Grafana & SNMP/API endpoints on an isolated **Out-of-Band (OOB) Management VLAN** unreachable from user/guest VLANs |
| **Grafana Access** | HTTP `:3001`, default lab login | Terminate **HTTPS (TLS 1.3)** via Nginx/Caddy reverse proxy, rotate admin credentials, enforce **SSO/LDAP + RBAC** (*Viewer* vs *Editor*) |
| **Retention & Alerting** | `7d` local Docker volume | Configure `30d–90d` TSDB retention (or Thanos/Mimir long-term storage) + **Grafana Alerting / Alertmanager** for WAN down, link saturation `> 80%`, and CPU temp `> 65 °C` |
| **Multi-Vendor Scale** | Dual MikroTik CCR1009 | Extend `prometheus.yml` with `unpoller` (Ubiquiti UniFi), `snmp_exporter` (Cisco/Fortinet/Palo Alto/Linksys), and `node_exporter`/`windows_exporter` (servers) |

## Live Traffic Spike Verification
Generated 3× 25 MB HTTPS bursts (~90 Mbps) strictly through `CCR1-MASTER` (`curl --interface 10.10.10.50 https://speed.cloudflare.com/__down?bytes=25000000 -o NUL`):
- **HA Reachability:** `4/4 UP` (`10.10.10.1`, `10.10.10.2`, `10.10.10.3`, `1.1.1.1`)
- **WAN Bandwidth (`CCR1-MASTER ether1 RX`):** Peak **`14.0 Mbps`** | Mean **`0.811 Mbps`** | Packet Drops **`0 ops/s`**
- **Hardware Telemetry:** CPU Load **`5% / 8%`**, Memory **`40.5% / 19.5%`**, CPU Temp **`55 °C / 61 °C`** (triggered automated Orange Warning threshold `>= 55 °C`)
- **Firewall & Connections:** Active Conns **`64` (Max `101`)** | Firewall Filter Hits spike **`2.11M`**

## Verification Evidence
- **NOC Overview — HA Reachability, CPU/Temp Threshold Warning, Uptime & Packet Drops:**
  ![Grafana NOC Overview](../evidence/screenshots/17a-grafana-noc-overview.png)
- **Live Traffic Burst (`Peak 14.0 Mbps`) & Multi-Target ICMP Latency:**
  ![Grafana NOC Traffic Spike](../evidence/screenshots/17b-grafana-noc-traffic-spike.png)
- **Hardware History (CPU/Temp) & Active IP Connections / Firewall Filter Hits:**
  ![Grafana NOC Hardware and Firewall](../evidence/screenshots/17c-grafana-noc-hardware-firewall.png)
