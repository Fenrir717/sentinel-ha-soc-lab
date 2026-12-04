#!/bin/bash
# Sentinel HA-SOC Lab — Wazuh Active Response: Auto-Delete VirusTotal-Confirmed Malware
# Deployed on endpoint: /var/ossec/active-response/bin/remove-threat.sh (chmod 750, root:wazuh)

LOCAL=`dirname $0`
cd $LOCAL
cd ../
PWD=`pwd`

read INPUT_JSON
FILENAME=$(echo "$INPUT_JSON" | jq -r '.parameters.alert.data.virustotal.source.file // empty')
COMMAND=$(echo "$INPUT_JSON" | jq -r '.command // empty')
LOG_FILE="${PWD}/../logs/active-responses.log"

if [ -z "$FILENAME" ] || [ "$COMMAND" != "add" ]; then
    exit 0
fi

# Safety guard: restrict automated deletion strictly to monitored lab paths
case "$FILENAME" in
    /opt/soc-test/*|/tmp/*)
        if rm -f "$FILENAME" 2>/dev/null; then
            echo "$(date '+%Y/%m/%d %H:%M:%S') $0: Successfully removed threat: $FILENAME" >> "$LOG_FILE"
        else
            echo "$(date '+%Y/%m/%d %H:%M:%S') $0: Error removing threat: $FILENAME" >> "$LOG_FILE"
        fi
        ;;
    *)
        echo "$(date '+%Y/%m/%d %H:%M:%S') $0: Refused delete outside safe lab scope: $FILENAME" >> "$LOG_FILE"
        ;;
esac
exit 0
