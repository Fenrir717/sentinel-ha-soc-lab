# Phase 1 — Layer-2 Switch Partitioning & 802.1Q VLAN Segmentation

## Objective
Safely partition a single physical **Linksys LGS328C (24-Port Gigabit + 4× 10G SFP+ Smart Managed Switch)** into **two completely isolated Layer-2 broadcast domains** — an untrusted WAN distribution zone (`VLAN 100`) and a trusted internal SOC lab zone (`VLAN 10`) — forcing 100% of inter-zone traffic through the dual MikroTik CCR1009 firewalls.

## Port Allocation Map

| Security Zone | VLAN ID | VLAN Name | Ports (Untagged / Access) | PVID | Ingress Filtering | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Untrusted WAN** | `100` | `WANUPSTREAM` | `Port 1`, `Port 3`, `Port 7` *(Port 2 excluded)* | `100` | **Enabled** | Distributes 1 upstream DHCP uplink (`Port 1`) to CCR1 `ether1` (`Port 7`) & CCR2 `ether1` (`Port 3`) |
| **Trusted Lab LAN** | `10` | `LANLAB` | `Port 4`, `Port 5`, `Port 6` | `10` | **Enabled** | Connects CCR1 `ether4` (`Port 4`), CCR2 `ether4` (`Port 5`), and SIEM Host (`Port 6`) |
| **Out-of-Band Mgmt** | `1` | `default` | `Port 8–28` (`Port 24` active mgmt) | `1` | Disabled | Prevents administrative lockout when modifying lab VLAN ports |

## Security Controls Applied
1. **802.1Q Separation:** Removed Ports `1–7` from default `VLAN 1` so neither the upstream link nor the lab workstation can reach the switch management plane (`192.168.1.251`) or cross broadcast domains.
2. **PVID Alignment:** Explicitly matched PVID (`100` for WAN ports, `10` for LAN ports) so incoming untagged frames are tagged into the correct internal VLAN.
3. **Ingress Filtering (`Enabled`):** Prevents **VLAN Hopping** by dropping any frame arriving on a port with a VLAN tag not belonging to that port's egress list.

## Step-by-Step Deployment Guide (Linksys LGS328C Web GUI)

### Step 1 — Out-of-Band Management Access
- Connect workstation Ethernet to **Port 24** (`VLAN 1`) and assign a temporary static IP (`192.168.1.10/24`).
- Open `http://192.168.1.251` in a browser and log in (after factory reset if needed, immediately rotate the default password).

### Step 2 — Create Isolated 802.1Q VLANs (`VLAN Management → VLAN Settings`)
- Add **VLAN ID `100`**, Name `WANUPSTREAM`.
- Add **VLAN ID `10`**, Name `LANLAB`.

### Step 3 — Assign Access Ports & Exclude from Default VLAN (`VLAN Management → Port to VLAN`)
- Select **VLAN `100`**: set Ports **`1`, `3`, `7`** to **Untagged** (leave all others Excluded).
- Select **VLAN `10`**: set Ports **`4`, `5`, `6`** to **Untagged**.
- Select **VLAN `1` (`default`)**: set Ports **`1–7`** to **Excluded** *(keep Ports `8–28` Untagged so Port 24 remains reachable)*.

### Step 4 — Configure PVID & Ingress Filtering (`VLAN Management → Port Settings`)
- Set Ports **`1`, `3`, `7`** → **PVID `100`**, **Ingress Filtering: `Enabled`**, **Frame Type: `Admit Only Untagged`**.
- Set Ports **`4`, `5`, `6`** → **PVID `10`**, **Ingress Filtering: `Enabled`**, **Frame Type: `Admit Only Untagged`**.

### Step 5 — Persist Configuration & Re-Patch to LAN
- Click **Save** (`Running Configuration → Startup Configuration`) so VLAN partitioning survives power cycles.
- Re-patch workstation Ethernet from Port 24 to **Port 6 (`VLAN 10`)** and configure static IP `10.10.10.50/24` (Gateway `10.10.10.1`).

## Production Hardening Blueprint (Real-World Enterprise Deployment)
While the lab partitions a single managed switch for dual-zone isolation, deploying Layer-2 segmentation in a **real production enterprise** requires the following hardening controls:

| Area | Lab Configuration | Production Enterprise Hardening (Secure Standard) |
| :--- | :--- | :--- |
| **Management VLAN** | Default `VLAN 1` (`Port 24`, HTTP `192.168.1.251`) | Migrate switch management to a dedicated **Out-of-Band (OOB) Management VLAN** (e.g., `VLAN 99`); never use `VLAN 1` for management or data |
| **Management Access** | HTTP Web GUI with local admin password | Disable HTTP/Telnet; enforce **HTTPS (TLS) + SSHv2** with **TACACS+/RADIUS** central authentication and Management ACLs restricted to jump hosts |
| **Access Port Security** | Static VLAN + PVID + Ingress Filtering | Enforce **IEEE 802.1X / NAC** (or Port Security max-MAC + Sticky MAC), **DHCP Snooping**, and **Dynamic ARP Inspection (DAI)** to block rogue devices & ARP spoofing |
| **Spanning Tree Protection** | Default STP | Enable **PortFast / Edge Port + BPDU Guard** on all access ports and **Root Guard** on distribution uplinks to prevent STP topology hijacking |
| **Unused Ports** | Left active in `VLAN 1` (`Port 8–23`) | Administratively **`shutdown`** all unused ports and assign them to an unrouted **Blackhole/Parking VLAN** (e.g., `VLAN 999`) |
| **Physical Redundancy** | Single Linksys LGS328C switch | Deploy dual switches in **Stacking / MC-LAG / vPC** with **LACP (`802.3ad`)** uplinks so a switch failure does not break firewall HA |

## Real-World Troubleshooting Log
- **Password Lockout & Factory Reset Timing:** Default credentials failed due to prior configuration. A short 3-second reset press only triggered a soft reboot; holding the reset pinhole for 12–15 seconds until all port LEDs flashed simultaneously performed a clean factory reset.
- **Alphanumeric-Only VLAN Validation:** LGS328C firmware (`v1.01.01.02`) rejects hyphens (`-`) in VLAN names, requiring `WANUPSTREAM` and `LANLAB`.
- **Multi-Port PVID Reset Quirk:** Selecting multiple ports in the `PVID & Ingress Filter` edit modal resets the PVID dropdown to `1 (default)`. Verified per-port state after apply.
- **Physical Port 2 Fault Recovery:** Physical `Port 2` had mechanical damage preventing RJ45 insertion. Cleanly migrated CCR1 `ether1` to `Port 7` (`VLAN 100`, `PVID 100`, `Ingress Filtering: Enabled`) and excluded `Port 7` from `VLAN 1`.

## Verification Evidence
- ![802.1Q VLAN Table](../evidence/screenshots/01a-linksys-vlan-8021q.png)
- ![PVID & Ingress Filtering](../evidence/screenshots/01b-linksys-vlan-pvid-ingress.png)
- ![LGS328C Dashboard Summary](../evidence/screenshots/01c-linksys-dashboard-vlan-summary.png)
