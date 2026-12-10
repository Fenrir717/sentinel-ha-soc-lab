# Phase 8 — Automated Enterprise NOC PDF Reporting (Python + Grafana Proxy API + n8n)

## Objective
Replace manual dashboard screenshots with a reproducible **Python NOC Automation Reporter** ([`scripts/noc_report_generator.py`](../scripts/noc_report_generator.py)) supporting two report formats:
1. **`basic`:** Concise technical utilization & hardware report (5 pages).
2. **`executive`:** Formal multi-chapter management report aligned with **ITIL 4, ISO/IEC 20000-1, ISO/IEC 27001:2022, & NIST SP 800-61** (`SLA 99.95%`, Cover Page, Scorecard, Risk Register, & Action Plan).

## Prerequisites
- **Phase 7** NOC stack running (`Grafana :3001`, `Prometheus :9090`, `MKTXP :49090`)
- Python **3.10+** installed
- **Microsoft Edge** or **Google Chrome** installed on the host (used in `--headless --print-to-pdf` mode so no GTK/Cairo DLLs are needed)
- *(Optional for Concept C)* **n8n** running (`http://127.0.0.1:5679`) with a Telegram Bot credential

## Architecture (Concept A + Concept C)
```text
[ Grafana (:3001) ] ◄──(Service Account Bearer Token, Role: Viewer)── [ noc_report_generator.py ]
   ├── /api/dashboards/uid/<UID>                      (Concept A: Dynamic Panels & PromQL)
   ├── /api/datasources/proxy/uid/<UID>/query_range   (Full + 4× Sub-Period Stats: Max/Avg/95th)
   └── /api/prometheus/grafana/api/v1/rules           (Live Alerting State)
                                                              │
[ n8n (:5679) — Concept C ] ──(Cron 1st @ 08:00 / Web Form)───┴──► [ PDF ] ──► [ Telegram ]
```

---

## Step-by-Step Deployment & Execution Guide

### Step 1 — Install Python Dependencies
```bash
pip install requests numpy jinja2 matplotlib
```

### Step 2 — Enable Per-Host Session Telemetry in `mktxp.conf`
Ensure these flags are enabled in [`configs/noc/mktxp.conf`](../configs/noc/mktxp.conf), then restart MKTXP:
```ini
connections = True
connection_stats = True
connection_stats_destinations = True
dhcp = True
dhcp_lease = True
```
```bash
docker restart noc-mktxp
```

### Step 3 — Create & Verify a Least-Privilege Grafana Service Account (`Viewer`)
1. Open Grafana (`http://127.0.0.1:3001`) → **Administration → Users and access → Service accounts → Add service account**.
2. Set **Name:** `noc-reporter`, **Role:** **`Viewer`** → click **Create** → **Add service account token**.
3. Save the token outside Git (e.g., `..\noc-grafana-lab\.noc_reporter_token`).
4. Verify Bearer token access against the Grafana Proxy API:
   ```powershell
   $tok = (Get-Content ..\.noc_reporter_token -Raw).Trim()
   Invoke-RestMethod -Uri "http://127.0.0.1:3001/api/datasources/proxy/uid/PBFA97CFB590B2093/api/v1/query?query=up" -Headers @{ Authorization = "Bearer $tok" }
   ```
   **Expected Output:** `status : success` with 8 targets.

### Step 4 — Generate Basic & Executive PDF Reports via CLI
```powershell
# 1. Basic technical report (last 6 hours, 4 slices)
python scripts/noc_report_generator.py --token-file ..\.noc_reporter_token --mode lab --report-type basic --hours 6 --out-dir .\reports

# 2. Executive Management Report (ITIL 4 / ISO 20000-1 / ISO 27001 / NIST SP 800-61, SLA 99.95%)
python scripts/noc_report_generator.py --token-file ..\.noc_reporter_token --mode monthly --report-type executive --month 2026-12 --dashboard-uid noc-report-template --incident-notes "Routine VRRP failover check passed; 0 ISP outages." --out-dir .\reports
```
**Expected Output:**
```text
REPORT_HTML=...\reports\noc_report_executive_monthly.html
REPORT_PDF=...\reports\noc_report_executive_monthly.pdf
```

### Step 5 — Automate Scheduling & Telegram PDF Delivery with n8n (Concept C)
1. Import [`configs/noc/n8n-noc-monthly-reporter.json`](../configs/noc/n8n-noc-monthly-reporter.json) into n8n (`http://127.0.0.1:5679`).
2. **Choose your execution bridge:**
   - **Option A (Containerized Runner):** Mount `scripts/` and `GRAFANA_TOKEN` inside the n8n container if Python + Chromium are installed there.
   - **Option B (Recommended Lightweight Host Bridge):** Run a small local HTTP runner on the host (`0.0.0.0:8787/generate`) that invokes `noc_report_generator.py` and returns the PDF binary, then point an **n8n HTTP Request** node to `http://host.docker.internal:8787/generate` (`Response Format: File`).
3. Attach your **Telegram Bot Credential** and **Chat ID** to the `Send PDF to NOC Telegram` node and **Publish** the workflow.
4. **Two ways to trigger:**
   - **Automatic:** Runs every **1st of the month at `08:00`** (`0 8 1 * *`).
   - **On-Demand Web Form:** Open `http://127.0.0.1:5679/form/noc-report-form`, choose **Report Format** (`executive` or `basic`), **Mode**, **Month**, **Dashboard UID** (`noc-report-template`), and type **Incident Notes** → PDF arrives in Telegram.

---

## Manual Step-by-Step Verification Guide (Grafana UI)
When verifying numbers manually or during automation downtime:

### Step 1 — Set Exact Time Window
Click the **Time Picker** (top-right clock icon) → enter explicit `From` / `To` dates (e.g., full month `01`–`31`, or weekly 7-day slices) → **Apply time range**.

### Step 2 — Read `Max` & `Avg (Mean)` on Dashboard Panels
Open any panel → **Edit** → right sidebar **Legend → Mode: `Table`** → enable **`Max`** and **`Mean`**.

### Step 3 — Compute `95th Percentile` via `Explore` or `CSV`
- **Option A (`Explore` → `Code` mode):**
  ```promql
  quantile_over_time(0.95, (rate(mktxp_interface_rx_byte_total{routerboard_name="CCR1-MASTER",name="ether1"}[2m]) * 8 / 1e6)[7d:1m])
  ```
- **Option B (`CSV` + Excel):** Click panel **`⋮` → Inspect → Data → Download CSV**, then run `=MAX(...)`, `=AVERAGE(...)`, and `=PERCENTILE.INC(..., 0.95)`.

### Step 4 — Capture Clean Appendix Graphs & Incident Evidence
- Press **`v`** (or **`⋮` → View**) on a panel for full-screen clean screenshots.
- Run `topk(10, mktxp_connection_stats{routerboard_name="CCR1-MASTER"})` in **Explore** (Table/Bar gauge view) for Top Active Endpoints.
- Open **Alerting → Alert rules → State history** for `FIRING` / `NORMAL` incident timestamps.

---

## Production Hardening Blueprint (Real-World Enterprise Deployment)

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **Authentication** | Local `.noc_reporter_token` (`Viewer` role) | Inject `GRAFANA_TOKEN` via **CI/CD Secrets / HashiCorp Vault** with 90-day automated rotation |
| **Scheduling & Delivery** | Host bridge / manual CLI | Schedule via **Kubernetes CronJob / GitLab CI** on the 1st of every month (`08:00`) and archive PDFs to **S3 + Slack/Email** |
| **Long-Term Retention** | `7d` local Prometheus TSDB | Configure **30d–90d Prometheus retention** (or **Thanos / Mimir**) so 4-week `--mode monthly` queries always have full history |
| **Multi-Site Scale** | Single site (`CCR1`, `CCR2`) | Parameterize a `sites.yaml` inventory looping across branch routers, UniFi controllers (`unpoller`), and ISP circuits |
| **TLS & Isolation** | `http://127.0.0.1:3001` | Run reporter inside **OOB Management VLAN** targeting **HTTPS (`https://grafana.internal`)** with CA verification |

## Verification Evidence
- **Live-Generated 5-Page Basic NOC Report PDF:**
  [`evidence/reports/sentinel-ha-noc-sample-report.pdf`](../evidence/reports/sentinel-ha-noc-sample-report.pdf)
- **Live-Generated 9-Page Executive Management Report PDF (ITIL 4 · ISO 20000-1 · ISO 27001 · NIST 800-61, SLA 99.95%):**
  [`evidence/reports/sentinel-ha-noc-executive-sample.pdf`](../evidence/reports/sentinel-ha-noc-executive-sample.pdf)
