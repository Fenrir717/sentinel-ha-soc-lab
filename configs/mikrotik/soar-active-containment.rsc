# Sentinel HA-SOC Lab — Phase 5: MikroTik RouterOS v7 SOAR Active Containment Config
# Apply identically on BOTH CCR1-MASTER (10.10.10.2) and CCR2-BACKUP (10.10.10.3)

# 1. Least-Privilege SOAR API Group & User (restricted strictly to SIEM/SOAR Host 10.10.10.50/32)
/user group add name=soar-group policy=read,write,api,rest-api
/user add name=soar-api group=soar-group password="<SOAR_API_PASSWORD>" address=10.10.10.50/32

# 2. Enable RouterOS v7 REST API strictly from SIEM/SOAR Host
/ip service set www disabled=no address=10.10.10.50/32

# 3. Top-Priority Layer-3 Drop Rules for Dynamic SOC-BLACKLIST (place-before=0)
/ip firewall filter add chain=input src-address-list=SOC-BLACKLIST action=drop log=yes log-prefix="SOC-AUTO-BLOCK-IN" comment="SOAR Auto-Blacklist Input" place-before=0
/ip firewall filter add chain=forward src-address-list=SOC-BLACKLIST action=drop log=yes log-prefix="SOC-AUTO-BLOCK-FWD" comment="SOAR Auto-Blacklist Forward" place-before=0
