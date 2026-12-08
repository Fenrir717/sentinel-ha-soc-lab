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
   - Useful PromQL queries added manually for NOC capacity & fault reporting:
     - **Router Uptime:** `mktxp_system_uptime` (Unit: `duration (s)`)
     - **Interface Bandwidth (Mbps):** `rate(mktxp_interface_rx_byte_total{name=~"ether1|ether4|vrrp.*"}[1m]) * 8 / 1e6`
     - **Packet Drops & Errors (pps):** `rate(mktxp_interface_rx_drop_total[1m]) + rate(mktxp_interface_tx_drop_total[1m])`
     - **ICMP Latency (ms):** `probe_duration_seconds{job="blackbox_icmp"} * 1000`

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
