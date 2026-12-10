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

1. **Install Python Dependencies (Windows / Linux Host):**
   ```bash
   pip install requests numpy jinja2 matplotlib
   ```
   *(PDF rendering uses headless Microsoft Edge / Google Chrome already installed on Windows/Linux — no GTK/Cairo DLLs required.)*
2. **Enable Per-Host Session Telemetry in `mktxp.conf`:**
   - Set `connection_stats = True`, `connection_stats_destinations = True`, `dhcp = True`, and `dhcp_lease = True` in [`configs/noc/mktxp.conf`](../configs/noc/mktxp.conf), then restart MKTXP:
     ```bash
     docker restart noc-mktxp
     ```
3. **Create & Verify a Least-Privilege Grafana Service Account (`Viewer`):**
   - Open Grafana (`http://127.0.0.1:3001`) → left menu **Administration → Users and access → Service accounts → Add service account**.
   - Name: `noc-reporter`, Role: **`Viewer`** → click **Create** → **Add service account token** → copy the token into a local file outside Git (e.g., `..\noc-grafana-lab\.noc_reporter_token`).
   - Verify token access against the Grafana Datasource Proxy API:
     ```powershell
     $tok = (Get-Content ..\.noc_reporter_token -Raw).Trim()
     Invoke-RestMethod -Uri "http://127.0.0.1:3001/api/datasources/proxy/uid/PBFA97CFB590B2093/api/v1/query?query=up" -Headers @{ Authorization = "Bearer $tok" }
     ```
4. **Run the Automated Report Generator:**
   ```powershell
   # Basic technical report (last 6 hours, 4 slices)
   python scripts/noc_report_generator.py --token-file ..\.noc_reporter_token --mode lab --report-type basic --hours 6 --out-dir .\reports

   # Executive Management Report (ITIL 4 / ISO 20000-1 / ISO 27001 / NIST SP 800-61, SLA 99.95%)
   python scripts/noc_report_generator.py --token-file ..\.noc_reporter_token --mode monthly --report-type executive --month 2026-12 --dashboard-uid noc-report-template --incident-notes "Routine VRRP failover check passed; 0 ISP outages." --out-dir .\reports
   ```
   - Outputs `reports/noc_report_<mode>.pdf` (`basic`) or `reports/noc_report_executive_<mode>.pdf` (`executive`).
5. **Automate Scheduling & Telegram PDF Delivery with n8n (Concept C):**
   - Import [`configs/noc/n8n-noc-monthly-reporter.json`](../configs/noc/n8n-noc-monthly-reporter.json) into n8n (`http://127.0.0.1:5679`).
   - Attach your Telegram Bot credential & Chat ID on the `Send PDF to NOC Telegram` node and mount `scripts/` + `GRAFANA_TOKEN` into the runner environment.
   - Supports both **Monthly Cron (`0 8 1 * *`)** and an **On-Demand n8n Web Form** where NOC engineers type incident/maintenance notes and receive the finished PDF directly in Telegram.

## Manual Step-by-Step Verification Guide (Grafana UI)
Before relying on automation, NOC engineers can extract and verify every metric manually via the Grafana Web UI:

1. **Step 1 — Set Exact Time Window:**
   - Click the **Time Picker** (top-right clock icon) → enter exact `From` / `To` dates (e.g., full month `01`–`31`, or weekly 7-day slices `01–07`, `08–14`, `15–21`, `22–end`) → click **Apply time range**.
2. **Step 2 — Read `Max` & `Avg (Mean)` Directly on Dashboard Panels:**
   - Open any panel → click **Edit** → in the right sidebar under **Legend**, set **Mode** to **`Table`** → under **Values**, enable **`Max`** and **`Mean`**.
3. **Step 3 — Compute `95th Percentile` & Raw Metrics via `Explore` or `CSV`:**
   - **Option A (PromQL in `Explore`):** Left menu **Explore** → select **Prometheus** → toggle **`Builder` → `Code`** → run:
     ```promql
     quantile_over_time(0.95, (rate(mktxp_interface_rx_byte_total{routerboard_name="CCR1-MASTER",name="ether1"}[2m]) * 8 / 1e6)[7d:1m])
     ```
   - **Option B (CSV + Excel):** On any dashboard panel, click **`⋮` → Inspect → Data → Download CSV**, then run `=MAX(...)`, `=AVERAGE(...)`, and `=PERCENTILE.INC(..., 0.95)` in Excel / Google Sheets.
4. **Step 4 — Capture Clean Appendix Graphs:**
   - On any panel, click **`⋮` → View** (or press **`v`**) for full-screen clean rendering before taking a screenshot, or click **Share → Direct link rendered image** if the *Grafana Image Renderer* plugin is installed.
5. **Step 5 — Check Top Active Endpoints & Incident History:**
   - **Top Active Endpoints:** In **Explore (`Code`)**, run `topk(10, mktxp_connection_stats{routerboard_name="CCR1-MASTER"})` and switch the visualization to **Table** or **Bar gauge**.
   - **Alert / Incident Evidence:** Open **Alerting → Alert rules**, click any rule, and open **State history** to view exact `FIRING` / `NORMAL` timestamps.

## Production Hardening Blueprint (Real-World Enterprise Deployment)

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **Authentication** | Local `.noc_reporter_token` (`Viewer` role) | Inject `GRAFANA_TOKEN` via **CI/CD Secrets / HashiCorp Vault** with automated 90-day token rotation |
| **Scheduling & Delivery** | Manual CLI execution on demand | Schedule via **Cron / Kubernetes CronJob / GitLab CI** on the 1st of every month (`08:00`) and deliver PDFs automatically to **Slack / Email / S3 Archive** |
| **Long-Term Retention** | `7d` local Prometheus TSDB | Configure **30d–90d Prometheus retention** (or **Thanos / Grafana Mimir**) so 4-week `--mode monthly` queries always have complete historical data |
| **Multi-Site & Multi-Vendor** | Single site (`CCR1-MASTER`, `CCR2-BACKUP`) | Parameterize a `sites.yaml` inventory looping across branch routers, UniFi controllers (`unpoller`), and ISP circuits to generate one consolidated or per-site PDF bundle |
| **TLS & Network Isolation** | `http://127.0.0.1:3001` | Run reporter inside the **OOB Management VLAN** targeting **HTTPS (`https://grafana.internal`)** with strict CA certificate verification |

## Verification Evidence
- **Live-Generated 5-Page Basic NOC Report PDF (Verified via Grafana Proxy API):**
  [`evidence/reports/sentinel-ha-noc-sample-report.pdf`](../evidence/reports/sentinel-ha-noc-sample-report.pdf)
- **Live-Generated 9-Page Executive Management Report PDF (ITIL 4 · ISO/IEC 20000-1 · ISO/IEC 27001:2022 · NIST SP 800-61, SLA 99.95%):**
  [`evidence/reports/sentinel-ha-noc-executive-sample.pdf`](../evidence/reports/sentinel-ha-noc-executive-sample.pdf)
