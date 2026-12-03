#!/var/ossec/framework/python/bin/python3
import json
import sys
import urllib.request
import urllib.error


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

    payload = {
        "timestamp": alert.get("timestamp", ""),
        "agent_name": agent.get("name", "wazuh.manager"),
        "rule_id": str(rule.get("id", "")),
        "rule_level": int(rule.get("level", 0)),
        "rule_description": rule.get("description", ""),
        "rule_groups": rule.get("groups", []),
        "mitre_id": ", ".join(mitre.get("id", [])) if mitre.get("id") else "N/A",
        "mitre_tactic": ", ".join(mitre.get("tactic", [])) if mitre.get("tactic") else "N/A",
        "mitre_technique": ", ".join(mitre.get("technique", [])) if mitre.get("technique") else "N/A",
        "srcip": data.get("srcip", "N/A"),
        "dstip": data.get("dstip", "N/A"),
        "dstport": data.get("dstport", "N/A"),
        "dstuser": data.get("dstuser", "N/A"),
        "protocol": data.get("protocol", "N/A"),
        "full_log": alert.get("full_log", ""),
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
