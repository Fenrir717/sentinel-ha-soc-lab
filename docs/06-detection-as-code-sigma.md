# Phase 6 — Detection-as-Code (Sigma HQ YAML → Multi-SIEM Compilation)

## Objective
Translate the hardware-verified detections built in Phases 2–4 (MikroTik RouterOS v7, Suricata 7.0.3 OWASP Top 10 & Port Scan, and Wazuh VirusTotal Active Response) into **vendor-agnostic Sigma HQ YAML rules** and compile them via `pySigma` / `sigma-cli` into **Splunk SPL** and **Elastic/Kibana Lucene** queries.

## Prerequisites
- Python **3.10+** installed (`python --version`)
- Local clone of this repository (`sentinel-ha-soc-lab`)

## Sigma Detection Catalog

| Sigma Rule (`detections/sigma/`) | What It Detects | MITRE ATT&CK | Severity | Compiled Targets |
| :--- | :--- | :--- | :--- | :--- |
| [`mikrotik_ssh_bruteforce.yml`](../detections/sigma/mikrotik_ssh_bruteforce.yml) | MikroTik SSH/WinBox brute-force (`>= 5` failures / `60s`) | `T1110`, `T1110.001` | `high` | [Splunk](../detections/compiled/splunk/mikrotik_ssh_bruteforce.spl) · [Elastic](../detections/compiled/elastic/mikrotik_ssh_bruteforce.lucene) |
| [`mikrotik_zeroleak_rfc1918_probe.yml`](../detections/sigma/mikrotik_zeroleak_rfc1918_probe.yml) | RFC1918 lateral probing (excluding benign `UDP/53` DNS fallback) | `T1046`, `T1018` | `medium` | [Splunk](../detections/compiled/splunk/mikrotik_zeroleak_rfc1918_probe.spl) · [Elastic](../detections/compiled/elastic/mikrotik_zeroleak_rfc1918_probe.lucene) |
| [`suricata_owasp_web_exploitation.yml`](../detections/sigma/suricata_owasp_web_exploitation.yml) | HTTP SQLi, LFI, XSS, OS Command Injection, & SSRF | `T1190`, `T1059.004`, `T1083` | `high` | [Splunk](../detections/compiled/splunk/suricata_owasp_web_exploitation.spl) · [Elastic](../detections/compiled/elastic/suricata_owasp_web_exploitation.lucene) |
| [`suricata_rapid_tcp_portscan.yml`](../detections/sigma/suricata_rapid_tcp_portscan.yml) | Rapid TCP SYN port scan & `sqlmap` scanner traffic | `T1046`, `T1595.002` | `high` | [Splunk](../detections/compiled/splunk/suricata_rapid_tcp_portscan.spl) · [Elastic](../detections/compiled/elastic/suricata_rapid_tcp_portscan.lucene) |
| [`linux_virustotal_malware_detection.yml`](../detections/sigma/linux_virustotal_malware_detection.yml) | High-confidence VirusTotal file detection (`Rule 87105`) | `T1203`, `T1204` | `critical` | [Splunk](../detections/compiled/splunk/linux_virustotal_malware_detection.spl) · [Elastic](../detections/compiled/elastic/linux_virustotal_malware_detection.lucene) |

---

## Step-by-Step Deployment Guide

### Step 1 — Install `sigma-cli` and SIEM Backends
```bash
pip install sigma-cli pysigma-backend-splunk pysigma-backend-elasticsearch
```
*(If `sigma` is not found on Windows, use `python -m sigma.cli.main` or add Python's `Scripts\` folder to `PATH`.)*

### Step 2 — Lint & Validate All Rules Against Sigma HQ Schema
```bash
sigma check detections/sigma/
```
**Expected Output:**
```text
Found 0 errors, 0 condition errors and 0 issues.
No validation issues found.
```

### Step 3 — Compile Sigma Rules to Splunk SPL & Elastic Lucene
**Linux / macOS (Bash):**
```bash
for f in detections/sigma/*.yml; do
  base=$(basename "$f" .yml)
  sigma convert --without-pipeline -t splunk -o "detections/compiled/splunk/${base}.spl" "$f"
  sigma convert --without-pipeline -t lucene -o "detections/compiled/elastic/${base}.lucene" "$f"
done
```
**Windows (PowerShell):**
```powershell
Get-ChildItem detections\sigma\*.yml | ForEach-Object {
  $base = $_.BaseName
  sigma convert --without-pipeline -t splunk -o "detections\compiled\splunk\$base.spl" $_.FullName
  sigma convert --without-pipeline -t lucene -o "detections\compiled\elastic\$base.lucene" $_.FullName
}
```

### Step 4 — Use Compiled Queries in Your SIEM
- **Splunk:** Paste the contents of `detections/compiled/splunk/*.spl` into **Splunk Search & Reporting** (prepend your index, e.g., `index=network_fw ...`) and save as a **Scheduled Alert**.
- **Elastic / Kibana:** Paste `detections/compiled/elastic/*.lucene` into **Kibana Discover** (or **Security → Rules → Create custom query rule**).

**Example Compiled Output (`mikrotik_zeroleak_rfc1918_probe.yml`):**
- **Splunk SPL:** `message="*LAB-BLOCK-CORP*" NOT (protocol="UDP" dstport=53)`
- **Elastic Lucene:** `message:*LAB\-BLOCK\-CORP* AND (NOT (protocol:UDP AND dstport:53))`

---

## Real-World Troubleshooting Log
- **MITRE Tag Hyphenation (`sigma check` error):** Sigma HQ schema requires hyphens, not underscores (e.g., `attack.credential-access`, `attack.initial-access` instead of `attack.credential_access`).
- **Integer vs. String Rule IDs:** Numeric log fields such as Wazuh `rule.id: 87105` must be unquoted integers in YAML so backend converters emit valid numeric comparisons.

## Production Hardening Blueprint (Real-World Enterprise Deployment)

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **Validation & CI/CD** | Manual local `sigma check` & `sigma convert` | Automate via **GitHub Actions / GitLab CI** on every Pull Request: block merge unless `sigma check` and compilation succeed with `0` errors |
| **Field Mapping Pipelines** | `--without-pipeline` (raw lab field names) | Maintain custom **`pySigma` processing pipelines** mapping Sigma generic fields to enterprise schemas (**Elastic ECS**, **Splunk CIM**, **Microsoft Sentinel ASIM**) |
| **Automated Unit Testing** | Manual live attack replay in lab | Pair every Sigma rule with **positive & negative JSON/EVTX test fixtures** (or **Atomic Red Team** replays) to verify true positives and suppress false positives in CI |
| **SIEM Deployment** | Exported `.spl` & `.lucene` artifacts in Git | Auto-deploy compiled detections from `main` to SIEM via API (**Elastic Detection Rules API**, **Splunk Saved Searches**, or **Terraform**) after a `7-day` staging bake-in |
| **Governance & Coverage** | 5 core lab rules | Enforce **`CODEOWNERS` peer review**, rule owners, runbook links, False Positive Rate (FPR) tracking, and automated **MITRE ATT&CK Navigator** heatmaps |
