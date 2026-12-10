# Phase 7 — NOC Network Observability (Grafana + Prometheus + SNMP + Blackbox + MKTXP)

## Objective
Complement the Wazuh security/log plane with a lightweight (~300 MB RAM) **NOC Performance & Availability Observability** stack polling real-time hardware, interface bandwidth, `pps` packet drops, and ICMP reachability from **Dual MikroTik CCR1009** routers (`10.10.10.2` & `10.10.10.3`) and the **VRRP VIP (`10.10.10.1`)**, complete with readable **Telegram NOC Alerting**.

## Prerequisites
- **Phase 2** completed (both CCR1009 routers reachable on `10.10.10.2` and `10.10.10.3` from host `10.10.10.50`)
- **Docker Desktop** running (`docker compose version`)
- A Telegram Bot Token & Chat ID (if enabling Grafana Alerting)

## Multi-Exporter Architecture
```text
[ CCR1-MASTER (10.10.10.2) & CCR2-BACKUP (10.10.10.3) ]
   ├── SNMPv2c Read-Only (UDP/161, 10.10.10.50/32) ──► SNMP Exporter (:9116) ──┐
   ├── RouterOS API (TCP/8728, 10.10.10.50/32)     ──► MKTXP Exporter (:49090) ─┼──► Prometheus (:9090) ──► Grafana (:3001)
   └── ICMP Probes (VIP .1, .2, .3, 1.1.1.1)       ──► Blackbox Exporter (:9115)┘                             │
                                                                                                               ▼
                                                                                                   [ Telegram NOC Alerts ]
```

---

## Step-by-Step Deployment Guide

### Step 1 — Enable Read-Only SNMP & Scoped API on Both MikroTik Routers
Run these commands in **WinBox → New Terminal** on **both** `CCR1-MASTER` and `CCR2-BACKUP` *(if `soar-api` was not created yet in Phase 5, create a read/api user first)*:
```routeros
/snmp community set [find default=yes] addresses=10.10.10.50/32 read-access=yes write-access=no
/snmp set enabled=yes trap-version=2
/ip service set api disabled=no address=10.10.10.50/32
```

### Step 2 — Prepare Config Files & Start the NOC Docker Stack
1. Copy the contents of [`configs/noc/`](../configs/noc/) into a local working directory (e.g., `noc-grafana-lab/`).
2. Edit `mktxp.conf` and replace `<SOAR_API_PASSWORD>` with your local RouterOS API password.
3. Verify `prometheus.yml` targets match your router IPs (`10.10.10.2`, `10.10.10.3`, `10.10.10.1`, `1.1.1.1`).
4. Launch the 5-container stack:
   ```bash
   docker compose up -d
   ```

### Step 3 — Verify All Exporters & Prometheus Targets
1. Check MKTXP raw metrics in a browser or terminal: `http://127.0.0.1:49090/metrics`
2. Open Prometheus Targets: `http://127.0.0.1:9090/targets`
   - **Expected Output:** All **8/8 targets** (`prometheus`, `blackbox_icmp` ×4, `snmp_mikrotik` ×2, `mktxp_mikrotik` ×1) show state **`UP`**.

### Step 4 — Import Dashboards in Grafana (`http://127.0.0.1:3001`)
1. Log in to Grafana (`admin` / `admin` on initial lab boot, then update password).
2. Open **Dashboards → New → Import** and upload [`configs/noc/sentinel-ha-noc-dashboard.json`](../configs/noc/sentinel-ha-noc-dashboard.json) (includes **Interface Packet Errors & Drops** in **`pps`**).
3. *(Optional for Phase 8 Concept A)* Also import [`configs/noc/noc-report-template-dashboard.json`](../configs/noc/noc-report-template-dashboard.json) (`uid: noc-report-template`) as a dedicated reporting template.

### Step 5 — Add Custom Panels & Configure Enterprise Traffic Reports (Manual UI)
1. Open the dashboard → click **Edit** (top-right) → **`+` → Add visualization** → select **Prometheus**.
2. Switch the query editor toggle from **`Builder`** to **`Code`** (right side of the query bar).
3. Paste a PromQL query and press `Shift + Enter` (**Run queries**):
   - **Router Uptime (`Stat`):** `mktxp_system_uptime` → Unit: `Time → duration (s)`
   - **Interface Bandwidth (`Time series`):** `rate(mktxp_interface_rx_byte_total{name=~"ether1|ether4|vrrp.*"}[1m]) * 8 / 1e6` → Unit: `Mbps`
   - **Packet Drops & Errors (`Time series`):** `rate(mktxp_interface_rx_drop_total[1m]) + rate(mktxp_interface_tx_drop_total[1m])` → Unit: **`packets/sec (pps)`**
   - **ICMP Latency (`Time series`):** `probe_duration_seconds{job="blackbox_icmp"} * 1000` → Unit: `ms`
4. Under **`> Options`**, set **Legend** to `Custom` (e.g., `{{routerboard_name}} {{name}}`).
5. In the right sidebar under **Legend**, set **Mode: `Table`** and enable **`Last *`**, **`Mean`**, and **`Max`**. Export raw CSV anytime via **Panel `⋮` → Inspect → Data → Download CSV**.

### Step 6 — Configure Proactive NOC Alerting & Clean Telegram Template
1. **Create the 4 Alert Rules** (import [`configs/noc/grafana-alert-rules.json`](../configs/noc/grafana-alert-rules.json) or create via **Alerting → Alert rules**):
   | Rule Group | Alert Rule | Condition & Duration | Severity |
   | :--- | :--- | :--- | :--- |
   | `NOC-Availability` | **HA Target or WAN Down (ICMP)** | `probe_success{job="blackbox_icmp"} < 1` for `1m` | `critical` |
   | `NOC-Availability` | **VRRP Failover (CCR2-BACKUP Active)** | `mktxp_interface_running{routerboard_name="CCR2-BACKUP",name="vrrp-lan"} > 0` for `0s` | `critical` |
   | `NOC-Hardware` | **MikroTik CPU Temperature High (> 60 C)** | `mktxp_system_cpu_temperature > 60` for `3m` | `warning` |
   | `NOC-Performance` | **WAN ICMP Latency High (> 50 ms)** | `probe_duration_seconds{job="blackbox_icmp"} * 1000 > 50` for `3m` | `warning` |
2. **Create Readable Notification Template:**
   - Go to **Alerting → Contact points → Notification templates → `+ Add notification template`**.
   - Name it `noc.telegram.message` and paste the Go template from [`configs/noc/grafana-telegram-template.json`](../configs/noc/grafana-telegram-template.json).
3. **Create & Test Telegram Contact Point:**
   - Go to **Contact points → `+ Create contact point`** → Name: `Telegram NOC Alerts`, Type: **`Telegram`**.
   - Enter your **BOT API Token** (without `bot` prefix) and **Chat ID**.
   - Expand **Optional Telegram settings** → set **Message** to `{{ template "noc.telegram.message" . }}` and **Parse mode** to **`None`** *(prevents `400 Bad Request` HTML entity errors)*.
   - Click **Test → Send test notification**, save, then update **Notification policies → Default policy** to `Telegram NOC Alerts`.

---

## Live Traffic Spike Verification
Generated 3× 25 MB HTTPS bursts (~90 Mbps) strictly through `CCR1-MASTER`:
```powershell
curl.exe --interface 10.10.10.50 https://speed.cloudflare.com/__down?bytes=25000000 -o NUL
```
- **HA Reachability:** `4/4 UP` (`10.10.10.1`, `10.10.10.2`, `10.10.10.3`, `1.1.1.1`)
- **WAN Bandwidth (`CCR1-MASTER ether1 RX`):** Peak **`14.0 Mbps`** | Mean **`0.811 Mbps`** | Packet Drops **`0 pps`**
- **Hardware Telemetry:** CPU Load **`5% / 8%`**, Memory **`40.5% / 19.5%`**, CPU Temp **`55 °C / 61 °C`** (triggered automated Orange Warning `>= 55 °C`)

## Production Hardening Blueprint (Real-World Enterprise Deployment)

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **SNMP Protocol** | `SNMPv2c` (`public`, locked to `10.10.10.50/32`) | Enforce **SNMPv3 (`authPriv`: SHA-256 + AES-128)** with unique per-site credentials; disable SNMPv1/v2c |
| **RouterOS API** | `api` (`TCP/8728`) | Enforce **`api-ssl` (`TCP/8729`, TLS)** with a dedicated **Read-Only** user (`policy=read,api`) |
| **Network Plane** | Shared lab VLAN (`10.10.10.0/24`) | Place Prometheus/Grafana & SNMP/API endpoints on an isolated **Out-of-Band (OOB) Management VLAN** |
| **Grafana Access** | HTTP `:3001`, default lab login | Terminate **HTTPS (TLS 1.3)** via Nginx/Caddy, rotate admin credentials, enforce **SSO/LDAP + RBAC** (*Viewer* vs *Editor*) |
| **Retention & Alerting** | `7d` local Docker volume | Configure `30d–90d` TSDB retention (or Thanos/Mimir) + **Alertmanager** for WAN down, link saturation `> 80%`, and temp `> 65 °C` |
| **Multi-Vendor Scale** | Dual MikroTik CCR1009 | Extend `prometheus.yml` with `node_exporter` (Linux SRE), `unpoller` (UniFi), and `snmp_exporter` (Cisco/Fortinet/Palo Alto) |

## Verification Evidence
- **NOC Overview — HA Reachability, CPU/Temp Warning, Uptime & Packet Drops:**
  ![Grafana NOC Overview](../evidence/screenshots/17a-grafana-noc-overview.png)
- **Live Traffic Burst (`Peak 14.0 Mbps`) & Multi-Target ICMP Latency:**
  ![Grafana NOC Traffic Spike](../evidence/screenshots/17b-grafana-noc-traffic-spike.png)
- **Hardware History & Active IP Connections / Firewall Filter Hits:**
  ![Grafana NOC Hardware and Firewall](../evidence/screenshots/17c-grafana-noc-hardware-firewall.png)
