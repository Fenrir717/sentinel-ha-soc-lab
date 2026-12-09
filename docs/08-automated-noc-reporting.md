# Phase 8 — Automated Enterprise NOC PDF Reporting (Python + Grafana Proxy API)

## Objective
Replace manual dashboard screenshots with a reproducible **Python NOC Automation Reporter** ([`scripts/noc_report_generator.py`](../scripts/noc_report_generator.py)) that authenticates via a least-privilege **Grafana Service Account (`Viewer`)** token, queries time-series metrics and alerting states through the **Grafana Datasource Proxy API**, computes **SLA & Capacity Planning** statistics (**Max, Avg, 95th Percentile**), renders Grafana Dark-Theme charts, and exports an executive-ready A4 PDF report.

## Architecture
```text
[ Grafana (:3001) ] ◄──(Service Account Bearer Token, Role: Viewer)── [ noc_report_generator.py ]
   ├── /api/datasources/proxy/uid/<UID>/api/v1/query_range  (Prometheus TSDB: Full + 4 Sub-Periods)
   ├── /api/prometheus/grafana/api/v1/rules                 (Live NOC Alerting Status)
   └── ──► [ NumPy Analytics (Max / Avg / 95th) ] ──► [ Matplotlib Dark Charts ] ──► [ Jinja2 + Edge PDF ]
```

## Report Contents Generated Automatically
1. **Full-Period & 4× Sub-Period Internet Utilization Tables:**
   - Dual-router WAN metrics (`CCR1-MASTER ether1` & `CCR2-BACKUP ether1`): **Service Capacity**, **Max Tx/Rx**, **Avg Tx/Rx**, **95th Percentile Tx/Rx**, and **Max/Avg Active IP Sessions**.
   - Supports `--mode lab` (4 equal time slices for rapid testing) and `--mode monthly` (4 weekly slices: Days 1–7, 8–14, 15–21, 22–end).
2. **Dual-Router Hardware Resource Summary (`CCR1-MASTER` vs `CCR2-BACKUP`):**
   - `Uptime`, `Max CPU (%)`, `Avg CPU (%)`, `Avg Memory (%)`, `Max Storage (%)`, and `Temperature (°C)`.
3. **Blackbox ICMP Availability & Latency Table:**
   - Availability (`%`), Avg Latency (`ms`), and Max Latency (`ms`) across `10.10.10.1` (VRRP VIP), `10.10.10.2`, `10.10.10.3`, and `1.1.1.1`.
4. **Grafana Dark-Theme Visual Appendix:**
   - Individual Tx/Rx bandwidth graphs with `Max | Avg | 95th` header overlays.
   - **2×2 Dual-Router Resource Grid** (`CPU`, `Memory`, `Storage`, `Temperature` + `Uptime` banner).
   - **Top Active Endpoints** horizontal bar chart sourced from MKTXP `connection_stats`.
5. **Live NOC Alerting & Incident Summary:**
   - Real-time status of all configured Grafana NOC Alert Rules (`NORMAL`, `PENDING`, `FIRING`).

## Step-by-Step Deployment & Execution Guide

1. **Install Python Dependencies:**
   ```bash
   pip install requests numpy jinja2 matplotlib
   ```
2. **Enable Per-Host Session Telemetry in `mktxp.conf`:**
   - Set `connection_stats = True` and `dhcp_lease = True` in [`configs/noc/mktxp.conf`](../configs/noc/mktxp.conf), then restart `noc-mktxp`.
3. **Create a Least-Privilege Grafana Service Account (`Viewer`):**
   - In Grafana: **Administration → Users and access → Service accounts → Add service account** (`noc-reporter`, Role: **`Viewer`**) → **Add service account token**.
   - Store the token locally outside Git (e.g., `.noc_reporter_token` or environment variable `GRAFANA_TOKEN`).
4. **Run the Automated Report Generator:**
   ```powershell
   # Rapid lab verification (last 6 hours, 4 slices)
   python scripts/noc_report_generator.py --token-file ..\.noc_reporter_token --mode lab --hours 6 --out-dir .\reports

   # Enterprise monthly report (4 weekly breakdowns)
   python scripts/noc_report_generator.py --token-file ..\.noc_reporter_token --mode monthly --month 2026-12 --out-dir .\reports
   ```

## Manual Verification & Extraction Guide (Grafana UI)
Before automating with Python, NOC engineers must know how to extract and verify every metric manually via the Grafana Web UI (useful for spot-checking numbers or during script downtime):

1. **Set Exact Time Windows (`Time Picker`):**
   - Click the top-right **Time Picker** and enter explicit `From` / `To` timestamps (e.g., full month `01`–`31`, or weekly 7-day slices `01–07`, `08–14`, `15–21`, `22–end`) → **Apply time range**.
2. **Extract `Max`, `Avg (Mean)`, and `95th Percentile`:**
   - **Dashboard Legend Table (`Max` & `Mean`):** Edit panel → right sidebar **Legend → Mode: `Table`** → enable **`Max`** and **`Mean`**.
   - **Direct `95th Percentile` via `Explore` (`Code` mode):**
     ```promql
     quantile_over_time(0.95, (rate(mktxp_interface_rx_byte_total{routerboard_name="CCR1-MASTER",name="ether1"}[2m]) * 8 / 1e6)[7d:1m])
     ```
   - **Spreadsheet Calculation (`CSV`):** Click panel **`⋮` → Inspect → Data → Download CSV**, then compute `=MAX(...)`, `=AVERAGE(...)`, and `=PERCENTILE.INC(..., 0.95)` in Excel / Google Sheets.
3. **Export Clean Panel Graphs:**
   - Press **`v`** (or **`⋮` → View**) for full-screen clean panel capture without dashboard clutter, or use **Share → Direct link rendered image** when the *Grafana Image Renderer* plugin is installed.
4. **Manual Top Endpoints & Alert History:**
   - **Top Active Endpoints:** Run `topk(10, mktxp_connection_stats{routerboard_name="CCR1-MASTER"})` in **Explore** (switch view to **Table** or **Bar gauge**).
   - **Incident Evidence:** Open **Alerting → Alert rules → State history** to inspect exact `FIRING` / `NORMAL` transition timestamps.

## Production Hardening Blueprint (Real-World Enterprise Deployment)

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **Authentication** | Local `.noc_reporter_token` (`Viewer` role) | Inject `GRAFANA_TOKEN` via **CI/CD Secrets / HashiCorp Vault** with automated 90-day token rotation |
| **Scheduling & Delivery** | Manual CLI execution on demand | Schedule via **Cron / Kubernetes CronJob / GitLab CI** on the 1st of every month (`08:00`) and deliver PDFs automatically to **Slack / Email / S3 Archive** |
| **Long-Term Retention** | `7d` local Prometheus TSDB | Configure **30d–90d Prometheus retention** (or **Thanos / Grafana Mimir**) so 4-week `--mode monthly` queries always have complete historical data |
| **Multi-Site & Multi-Vendor** | Single site (`CCR1-MASTER`, `CCR2-BACKUP`) | Parameterize a `sites.yaml` inventory looping across branch routers, UniFi controllers (`unpoller`), and ISP circuits to generate one consolidated or per-site PDF bundle |
| **TLS & Network Isolation** | `http://127.0.0.1:3001` | Run reporter inside the **OOB Management VLAN** targeting **HTTPS (`https://grafana.internal`)** with strict CA certificate verification |

## Verification Evidence
- **Live-Generated 5-Page Lab Report PDF (Verified via Grafana Proxy API):**
  [`evidence/reports/sentinel-ha-noc-sample-report.pdf`](../evidence/reports/sentinel-ha-noc-sample-report.pdf)
