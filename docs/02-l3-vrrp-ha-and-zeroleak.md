# Phase 2 — Dual MikroTik CCR1009 High Availability (VRRP) & Zero-Leak Containment

## Architecture Highlights
- **Active-Standby Gateway (VRRP v3, `VRID 10`):**
  - `CCR1-MASTER` (`10.10.10.2/24`, Priority `200`, `preemption-mode=yes`)
  - `CCR2-BACKUP` (`10.10.10.3/24`, Priority `100`, `preemption-mode=yes`)
  - Shared Virtual IP: **`10.10.10.1/32`** *(uses `/32` per MikroTik best practices to prevent duplicate `/24` connected routes on `ether4` + `vrrp`)*
- **Netwatch WAN Health Tracking (Anti-Blackhole):**
  - Standard VRRP only monitors LAN health (`ether4`). To prevent blackhole routing if `CCR1`'s WAN (`ether1`) drops while power stays up, Netwatch probes `1.1.1.1` every `5s`:
    - On failure → lowers `vrrp1-lan` priority `200 → 50` and logs `WAN DOWN`, forcing immediate takeover by `CCR2-BACKUP`.
    - On recovery → restores `vrrp1-lan` priority `50 → 200` and logs `WAN UP`, triggering clean preemption back to `CCR1-MASTER`.

## Defense-in-Depth: Zero-Leak Egress Containment
Because the upstream lab link sits behind an enterprise firewall with **Layer-7 Deep Packet Inspection (DPI)** and an active SOC, **15 identical firewall rules** were deployed on **both** `CCR1` and `CCR2` (ensuring containment survives failover):

| Layer | Threat / Leak Vector | Control Implemented |
| :--- | :--- | :--- |
| **L2** | MNDP/CDP/LLDP/MAC-WinBox broadcasts leaking onto upstream switch | Restricted `neighbor discovery`, `mac-server`, and `mac-winbox` strictly to `LAN-ONLY` (`ether4`) |
| **L3** | Accidental scan/ping from lab toward upstream RFC1918 / CGNAT / Link-Local ranges | Top-priority `chain=forward` & `chain=output` drop (`LAB-BLOCK-CORP` / `CCR-OUT-BLOCK-CORP`) with micro-exception for `UDP 67–68` DHCP Client lease/renew |
| **L4** | Stray `nmap`, SSH (`22`), SMB (`445`), or reverse shells exiting `ether1` | Strict egress allowlist (`TCP 80,443`; `UDP 53,123` & `ICMP` to `1.1.1.1`/`8.8.8.8` only) followed by Default-Deny + Log (`LAB-EGRESS-DROP`) |
| **L7** | Attack simulation payloads over `80/443` triggering upstream DPI | 1-command **Air-Gap Mode** kill-switch ([airgap-killswitch.rsc](../configs/mikrotik/airgap-killswitch.rsc)) disables `LAB-INET-ALLOW` while keeping `10.10.10.0/24` 100% operational |

## Step-by-Step Deployment Guide (MikroTik WinBox Terminal)
1. **Initial Access via WinBox:**
   - Connect laptop (`Port 6`, `VLAN 10`, `10.10.10.50/24`) and open **WinBox** (`Neighbors` tab on `ether4` LAN side).
   - Reset routers to clean baseline if previously used (`/system reset-configuration no-defaults=yes keep-users=yes`).
2. **Apply Master & Backup Configs:**
   - On **CCR1-MASTER**, open **New Terminal** and apply [`configs/mikrotik/ccr1-master-vrrp-zeroleak.rsc`](../configs/mikrotik/ccr1-master-vrrp-zeroleak.rsc) (sets `ether4` `10.10.10.2/24`, `vrrp1-lan` `VRID 10` Priority `200`, VIP `10.10.10.1/32`, Netwatch `1.1.1.1`, 15 Zero-Leak firewall rules, NTP, and remote syslog `10.10.10.50:514`).
   - On **CCR2-BACKUP**, open **New Terminal** and apply [`configs/mikrotik/ccr2-backup-vrrp-zeroleak.rsc`](../configs/mikrotik/ccr2-backup-vrrp-zeroleak.rsc) (`ether4` `10.10.10.3/24`, `vrrp-lan` `VRID 10` Priority `100`, VIP `10.10.10.1/32`, and identical 15 Zero-Leak rules).
3. **Verify VRRP, Firewall & Logging State:**
   ```routeros
   /interface vrrp print detail
   /ip address print
   /ip firewall filter print stats
   /tool netwatch print
   /system logging print
   ```
4. **Verify Zero-Leak & Failover from Workstation (`10.10.10.50`):**
   ```powershell
   # 1. Allowed public DNS/ICMP
   ping -n 3 -S 10.10.10.50 1.1.1.1
   # 2. Blocked RFC1918 upstream (must 100% drop & log LAB-BLOCK-CORP)
   ping -n 2 -S 10.10.10.50 172.31.254.254
   # 3. Blocked non-allowlisted port (must fail & log LAB-EGRESS-DROP)
   Test-NetConnection -ComputerName 1.1.1.1 -Port 22
   ```
   - **Failover Test:** Start a continuous `ping -t -S 10.10.10.50 1.1.1.1`, disable `ether1` on CCR1 (`/interface ethernet disable ether1`), observe `~2s` failover to CCR2, then re-enable `ether1` to verify automatic preemption.
5. **Toggle Air-Gap Mode Before Offensive Testing:**
   ```routeros
   # Engage Air-Gap Mode (run on BOTH CCR1 and CCR2)
   /ip firewall filter disable [find comment~"LAB-INET-ALLOW"]
   # Restore allowlisted internet egress
   /ip firewall filter enable [find comment~"LAB-INET-ALLOW"]
   ```

## Live Hardware Verification Results
1. **Zero-Leak Enforcement (`10.10.10.50`):**
   - `ping -S 10.10.10.50 1.1.1.1` → **Reply `2ms` (`0% loss`)**
   - `ping -S 10.10.10.50 172.31.254.254` → **`100% loss`** + logged as `LAB-BLOCK-CORP`
   - `TCP/22 → 1.1.1.1` → **`Connected: False`** + logged as `LAB-EGRESS-DROP`
2. **Live WAN Failover & Recovery Test (NTP-Synchronized Across Both Routers):**
   - `16:03:39` — `CCR1` `ether1` disabled → Netwatch lowers priority to `50` → `CCR1` logs `vrrp1-lan now BACKUP` | `CCR2` logs `vrrp-lan now MASTER`
   - Continuous 45s ping log ([vrrp-failover-ping-log.txt](../evidence/vrrp-failover-ping-log.txt)): **44/45 packets succeeded (`97.8%`)**, only **1 single packet lost (`#32` at `16:03:41`)**, recovered at **`16:03:43` (`~2s` convergence!)**
   - `16:06:19–16:06:27` — `CCR1` `ether1` re-enabled → Netwatch restores priority `200` → `CCR1` preempts back to `MASTER` | `CCR2` returns to `BACKUP`

## Production Hardening Blueprint (Real-World Enterprise Deployment)
In a **real production enterprise**, the Dual-Router VRRP + Zero-Leak design scales into a hardened edge/core gateway with the following upgrades:

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **WAN Redundancy** | 1 shared upstream uplink split via `VLAN 100` | Dual independent ISPs (ISP-A on `CCR1`, ISP-B on `CCR2`) with **BGP / Recursive Routing** or **SD-WAN** for true upstream path diversity |
| **VRRP Security & State** | VRRP v3 on shared LAN (`ether4`), stateless failover | Enable **VRRP Authentication** (AH/MD5 on VRRPv2 or dedicated isolated sync VLAN) + **Connection Tracking Sync** (`sync-connection-tracking=yes`) for stateful zero-drop TCP failover |
| **Health Probing** | Single Netwatch ICMP probe (`1.1.1.1`) | Use **multi-target health checks** (e.g., `1.1.1.1` AND `8.8.8.8` via recursive routes/script) to prevent false failover if a single public DNS target flaps |
| **Router Management Plane** | WinBox (`8291`) & SSH (`22`) on `10.10.10.0/24` | Disable unused services (`telnet`, `ftp`, `www`, `api`); restrict `ssh` (Ed25519 key-only) & `winbox` strictly to an **OOB Management VLAN / WireGuard Bastion** with central RADIUS/TACACS+ |
| **Logging & Config Backup** | Plaintext `UDP/514` syslog to `10.10.10.50` | Forward logs via **TLS Syslog (`TCP/6514`)** through a hardened relay; automate encrypted daily config backups (Oxidized/Ansible) to a private Git repo |
| **Air-Gap / Containment** | Manual kill-switch script on both routers | Enforce **Zone-Based Firewall / Zero-Trust Egress** with TLS inspection (NGFW) and centralized policy orchestration (Ansible/Terraform) to prevent config drift between Primary & Backup |

## Real-World Troubleshooting Log
- **RouterOS v7 Syslog Syntax Changes:** Removed deprecated `bsd-syslog=yes`, renamed action from `remote-siem` to alphanumeric `remotesiem`, and split comma-separated logging topics into individual rules (since RouterOS evaluates comma-separated topics with `AND` logic rather than `OR`).
- **Netwatch Interface Name Mismatch:** Caught during live inspection that CCR1's VRRP interface was named `vrrp1-lan` while the initial Netwatch script referenced `vrrp-lan`; patched and verified via live failover.

## Verification Evidence
- ![CCR1 VRRP Master](../evidence/screenshots/02a-ccr1-vrrp-master.png)
- ![CCR2 VRRP Backup](../evidence/screenshots/02b-ccr2-vrrp-backup.png)
- ![Zero-Leak Firewall Rules](../evidence/screenshots/03-ccr1-zero-leak-firewall.png)
- ![Zero-Leak Firewall Logs](../evidence/screenshots/04-ccr1-zero-leak-logs.png)
- ![CCR1 Failover & Recovery Log](../evidence/screenshots/05a-ccr1-vrrp-failover-recovery.png)
- ![CCR2 Failover Takeover Log](../evidence/screenshots/05b-ccr2-failover-takeover.png)
