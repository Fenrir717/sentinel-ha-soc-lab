# ==============================================================================
# CCR2-BACKUP (Standby) — MikroTik CCR1009-7G-1C-1S+ (RouterOS v7)
# VRRP Standby (Priority 100) + Identical Zero-Leak Containment & Syslog
# ==============================================================================

/system identity set name=CCR2-BACKUP

# --- 1. LAN, VRRP Standby (Priority 100), & NAT ---
/ip address add address=10.10.10.3/24 interface=ether4 comment="LAN Physical CCR2"
/interface vrrp add name=vrrp-lan interface=ether4 vrid=10 priority=100 interval=1s preemption-mode=yes
/ip address add address=10.10.10.1/32 interface=vrrp-lan comment="VRRP Virtual Gateway"
/ip firewall nat add chain=srcnat out-interface=ether1 action=masquerade comment="NAT Lab to WAN"

# --- 2. WAN DHCP Client ---
/ip dhcp-client add interface=ether1 disabled=no use-peer-dns=no use-peer-ntp=no add-default-route=yes
/ip dns set servers=1.1.1.1,8.8.8.8 allow-remote-requests=no

# --- 3. Management Plane Hardening (ISO 27001 A.8.20) ---
/ip service disable telnet,ftp,www,api,api-ssl
/ip service set winbox address=10.10.10.50/32
/ip service set ssh address=10.10.10.50/32

# --- 4. NTP Time Sync & Remote Syslog UDP/514 -> Wazuh SIEM (10.10.10.50) ---
/system clock set time-zone-name=Asia/Jakarta
/system ntp client set enabled=yes
/system ntp client servers add address=id.pool.ntp.org

/system logging action add name=remotesiem target=remote remote=10.10.10.50 remote-port=514
/system logging add topics=firewall action=remotesiem
/system logging add topics=account action=remotesiem
/system logging add topics=vrrp action=remotesiem
/system logging add topics=critical action=remotesiem
/system logging add topics=error action=remotesiem
/system logging add topics=system,info action=remotesiem

# --- 5. Zero-Leak Lab Containment Address Lists ---
/ip firewall address-list
add list=BLOCK-UPSTREAM-PRIVATE address=10.0.0.0/8 comment="RFC1918 10/8"
add list=BLOCK-UPSTREAM-PRIVATE address=172.16.0.0/12 comment="RFC1918 172.16/12"
add list=BLOCK-UPSTREAM-PRIVATE address=192.168.0.0/16 comment="RFC1918 192.168/16"
add list=BLOCK-UPSTREAM-PRIVATE address=100.64.0.0/10 comment="CGNAT 100.64/10"
add list=BLOCK-UPSTREAM-PRIVATE address=169.254.0.0/16 comment="Link-Local"
add list=LAB-LOCAL address=10.10.10.0/24 comment="Isolated Lab Subnet"

# --- 6. Identical 15 Firewall Filter Rules (Ensures Zero-Leak holds during Failover!) ---
/ip firewall filter
add chain=input connection-state=established,related action=accept comment="Allow Established Input"
add chain=input in-interface=ether1 protocol=udp src-port=67 dst-port=68 action=accept comment="Allow DHCP Client Reply from Upstream"
add chain=input protocol=vrrp in-interface=ether4 action=accept comment="Allow VRRP Heartbeat"
add chain=input src-address=10.10.10.50 in-interface=ether4 action=accept comment="Allow Admin Workstation"
add chain=input in-interface=ether1 action=drop log=yes log-prefix="WAN-DROP " comment="Drop & Log WAN Input"

add chain=forward out-interface=ether1 dst-address-list=BLOCK-UPSTREAM-PRIVATE action=drop log=yes log-prefix="LAB-BLOCK-CORP " comment="BLOCK ALL PRIVATE CORP NETWORKS UPSTREAM"
add chain=forward connection-state=established,related action=accept comment="Allow Established Forward"
add chain=forward out-interface=ether1 src-address-list=LAB-LOCAL protocol=tcp dst-port=80,443 action=accept comment="LAB-INET-ALLOW HTTP/HTTPS updates"
add chain=forward out-interface=ether1 src-address-list=LAB-LOCAL protocol=udp dst-port=53,123 dst-address=1.1.1.1 action=accept comment="LAB-INET-ALLOW DNS/NTP Cloudflare"
add chain=forward out-interface=ether1 src-address-list=LAB-LOCAL protocol=udp dst-port=53,123 dst-address=8.8.8.8 action=accept comment="LAB-INET-ALLOW DNS/NTP Google"
add chain=forward out-interface=ether1 src-address-list=LAB-LOCAL protocol=icmp dst-address=1.1.1.1 action=accept comment="LAB-INET-ALLOW Ping Failover Test"
add chain=forward out-interface=ether1 src-address-list=LAB-LOCAL protocol=icmp dst-address=8.8.8.8 action=accept comment="LAB-INET-ALLOW Ping Failover Test"
add chain=forward out-interface=ether1 action=drop log=yes log-prefix="LAB-EGRESS-DROP " comment="DEFAULT DROP ALL OTHER OUTBOUND TO UPSTREAM"

add chain=output out-interface=ether1 protocol=udp src-port=68 dst-port=67 action=accept comment="Allow DHCP Client Request/Renew on ether1"
add chain=output out-interface=ether1 dst-address-list=BLOCK-UPSTREAM-PRIVATE action=drop log=yes log-prefix="CCR-OUT-BLOCK-CORP " comment="Block CCR Output to Corp Private"

# --- 7. Layer-2 Stealth on Upstream WAN (ether1) ---
/interface list add name=LAN-ONLY
/interface list member add list=LAN-ONLY interface=ether4
/ip neighbor discovery-settings set discover-interface-list=LAN-ONLY
/tool mac-server set allowed-interface-list=LAN-ONLY
/tool mac-server mac-winbox set allowed-interface-list=LAN-ONLY
/tool mac-server ping set enabled=no
