#!/var/ossec/framework/python/bin/python3
import json
import sys
import urllib.request
import urllib.error


def clean_md(val):
    if val is None:
        return "N/A"
    s = str(val)
    # Prevent Telegram Markdown v1 parse entity errors (400 Bad Request)
    for ch in ("`", "*", "_", "[", "]"):
        s = s.replace(ch, " " if ch == "`" else "-")
    return s[:900]


def main():
    if len(sys.argv) < 4:
        sys.exit(1)

    alert_file = sys.argv[1]
    hook_url = sys.argv[3]

    with open(alert_file, "r", encoding="utf-8") as f:
        alert = json.load(f)

    rule = alert.get("rule", {})
    mitre = rule.get("mitre", {})
    data = alert.get("data", {})
    agent = alert.get("agent", {})
    vt = data.get("virustotal", {}) if isinstance(data.get("virustotal"), dict) else {}

    srcip = data.get("srcip") or data.get("src_ip") or agent.get("ip") or "N/A"
    dstip = data.get("dstip") or data.get("dest_ip") or "N/A"
    dstport = data.get("dstport") or data.get("dest_port") or "N/A"
    proto = data.get("protocol") or data.get("proto") or "N/A"
    dstuser = data.get("dstuser") or (vt.get("source", {}).get("file") if isinstance(vt.get("source"), dict) else None) or "N/A"

    full_log = alert.get("full_log", "")
    if not full_log and vt:
        src_file = vt.get("source", {}).get("file", "unknown") if isinstance(vt.get("source"), dict) else "unknown"
        pos = vt.get("positives", "?")
        tot = vt.get("total", "?")
        full_log = f"VirusTotal Malicious File: {src_file} | Detections: {pos}/{tot} engines | Auto-Remediation: remove-threat.sh triggered"
    elif not full_log and isinstance(data.get("alert"), dict):
        full_log = f"Suricata SID {data['alert'].get('signature_id','?')}: {data['alert'].get('signature','')}"

    payload = {
        "timestamp": alert.get("timestamp", ""),
        "agent_name": clean_md(agent.get("name", "wazuh.manager")),
        "rule_id": str(rule.get("id", "")),
        "rule_level": int(rule.get("level", 0)),
        "rule_description": clean_md(rule.get("description", "")),
        "rule_groups": rule.get("groups", []),
        "mitre_id": ", ".join(mitre.get("id", [])) if mitre.get("id") else "N/A",
        "mitre_tactic": clean_md(", ".join(mitre.get("tactic", []))) if mitre.get("tactic") else "N/A",
        "mitre_technique": clean_md(", ".join(mitre.get("technique", []))) if mitre.get("technique") else "N/A",
        "srcip": clean_md(srcip),
        "dstip": clean_md(dstip),
        "dstport": clean_md(dstport),
        "dstuser": clean_md(dstuser),
        "protocol": clean_md(proto),
        "full_log": clean_md(full_log),
    }

    req = urllib.request.Request(
        hook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            resp.read()
    except urllib.error.URLError as e:
        sys.stderr.write(f"custom-n8n webhook error: {e}\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
