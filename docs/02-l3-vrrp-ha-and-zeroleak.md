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

## Live Hardware Verification Results
1. **Zero-Leak Enforcement (`10.10.10.50`):**
   - `ping -S 10.10.10.50 1.1.1.1` → **Reply `2ms` (`0% loss`)**
   - `ping -S 10.10.10.50 172.31.254.254` → **`100% loss`** + logged as `LAB-BLOCK-CORP`
   - `TCP/22 → 1.1.1.1` → **`Connected: False`** + logged as `LAB-EGRESS-DROP`
2. **Live WAN Failover & Recovery Test (NTP-Synchronized Across Both Routers):**
   - `16:03:39` — `CCR1` `ether1` disabled → Netwatch lowers priority to `50` → `CCR1` logs `vrrp1-lan now BACKUP` | `CCR2` logs `vrrp-lan now MASTER`
   - Continuous 45s ping log ([vrrp-failover-ping-log.txt](../evidence/vrrp-failover-ping-log.txt)): **44/45 packets succeeded (`97.8%`)**, only **1 single packet lost (`#32` at `16:03:41`)**, recovered at **`16:03:43` (`~2s` convergence!)**
   - `16:06:19–16:06:27` — `CCR1` `ether1` re-enabled → Netwatch restores priority `200` → `CCR1` preempts back to `MASTER` | `CCR2` returns to `BACKUP`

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
