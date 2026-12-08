# Phase 6 — Detection-as-Code (Sigma HQ YAML → Multi-SIEM Compilation)

## Objective
Translate the live, hardware-verified detections built across Phases 2–4 (MikroTik RouterOS v7, Suricata 7.0.3 OWASP Top 10 & Port Scan, and Wazuh VirusTotal Active Response) into **vendor-agnostic Sigma HQ YAML rules** and compile them automatically via `pySigma` / `sigma-cli` into **Splunk SPL** and **Elastic/Kibana Lucene** queries — demonstrating a portable **Detection-as-Code (DaC)** workflow.

## Sigma Detection Catalog (`sigma check`: 0 Errors, 0 Issues)

| Sigma Rule (`detections/sigma/`) | MITRE ATT&CK | Severity | Compiled Targets |
| :--- | :--- | :--- | :--- |
| [`mikrotik_ssh_bruteforce.yml`](../detections/sigma/mikrotik_ssh_bruteforce.yml) | `T1110`, `T1110.001` | `high` | [Splunk SPL](../detections/compiled/splunk/mikrotik_ssh_bruteforce.spl) · [Elastic Lucene](../detections/compiled/elastic/mikrotik_ssh_bruteforce.lucene) |
| [`mikrotik_zeroleak_rfc1918_probe.yml`](../detections/sigma/mikrotik_zeroleak_rfc1918_probe.yml) | `T1046`, `T1018` | `medium` | [Splunk SPL](../detections/compiled/splunk/mikrotik_zeroleak_rfc1918_probe.spl) · [Elastic Lucene](../detections/compiled/elastic/mikrotik_zeroleak_rfc1918_probe.lucene) |
| [`suricata_owasp_web_exploitation.yml`](../detections/sigma/suricata_owasp_web_exploitation.yml) | `T1190`, `T1059.004`, `T1059.007`, `T1083`, `T1552.005` | `high` | [Splunk SPL](../detections/compiled/splunk/suricata_owasp_web_exploitation.spl) · [Elastic Lucene](../detections/compiled/elastic/suricata_owasp_web_exploitation.lucene) |
| [`suricata_rapid_tcp_portscan.yml`](../detections/sigma/suricata_rapid_tcp_portscan.yml) | `T1046`, `T1595.002` | `high` | [Splunk SPL](../detections/compiled/splunk/suricata_rapid_tcp_portscan.spl) · [Elastic Lucene](../detections/compiled/elastic/suricata_rapid_tcp_portscan.lucene) |
| [`linux_virustotal_malware_detection.yml`](../detections/sigma/linux_virustotal_malware_detection.yml) | `T1203`, `T1204` | `critical` | [Splunk SPL](../detections/compiled/splunk/linux_virustotal_malware_detection.spl) · [Elastic Lucene](../detections/compiled/elastic/linux_virustotal_malware_detection.lucene) |

## Step-by-Step Reproducible Workflow (`pySigma` / `sigma-cli`)

### 1. Install `sigma-cli` and SIEM Backends
```bash
pip install sigma-cli pysigma-backend-splunk pysigma-backend-elasticsearch
```

### 2. Lint & Validate All Rules Against Sigma HQ Schema
```bash
sigma check detections/sigma/
# Expected Output:
# Found 0 errors, 0 condition errors and 0 issues.
# No validation issues found.
```

### 3. Compile Automatically to Splunk SPL & Elastic Lucene
```bash
for f in detections/sigma/*.yml; do
  base=$(basename "$f" .yml)
  sigma convert --without-pipeline -t splunk -o "detections/compiled/splunk/${base}.spl" "$f"
  sigma convert --without-pipeline -t lucene -o "detections/compiled/elastic/${base}.lucene" "$f"
done
```

## Example Compiled Output (`mikrotik_zeroleak_rfc1918_probe.yml` — with Anti-FP DNS Filter)
- **Splunk SPL:**
  ```spl
  message="*LAB-BLOCK-CORP*" NOT (protocol="UDP" dstport=53)
  ```
- **Elastic / Kibana Lucene:**
  ```lucene
  message:*LAB\-BLOCK\-CORP* AND (NOT (protocol:UDP AND dstport:53))
  ```

## Production Hardening Blueprint (Real-World Enterprise Deployment)
Operating **Detection-as-Code (DaC)** in a **real production enterprise** turns manual CLI compilation into an automated, peer-reviewed **GitOps Security Engineering Pipeline**:

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **Validation & CI/CD** | Manual local `sigma check` & `sigma convert` | Automate via **GitHub Actions / GitLab CI** on every Pull Request: block merge unless `sigma check`, YAML linting, and compilation succeed with `0` errors |
| **Field Mapping Pipelines** | `--without-pipeline` (raw lab field names) | Maintain custom **`pySigma` processing pipelines** mapping Sigma generic fields to enterprise schemas (**Elastic ECS**, **Splunk CIM**, **Microsoft Sentinel ASIM**) |
| **Automated Unit Testing** | Manual live attack replay in lab | Pair every Sigma rule with **positive & negative JSON/EVTX test fixtures** (or **Atomic Red Team** purple-team replays) so CI verifies both true-positive firing and false-positive suppression |
| **SIEM Deployment** | Exported `.spl` & `.lucene` artifacts in Git | Auto-deploy compiled detections from `main` to SIEM via API (e.g., **Elastic Detection Rules API**, **Splunk Saved Searches**, or **Terraform**) with `dry-run` / staging bake-in (`7 days`) before paging SOC |
| **Governance & Coverage** | 5 core lab rules | Enforce mandatory **Peer Review (`CODEOWNERS`)**, **Rule Owners**, **Runbook Links**, **False Positive Rate (FPR) metrics**, and automated **MITRE ATT&CK Navigator** heatmaps to track detection gaps |
