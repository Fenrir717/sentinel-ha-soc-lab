# ==============================================================================
# Air-Gap Mode Kill-Switch (Anti-Layer 7 DPI Containment)
# Run on BOTH CCR1-MASTER and CCR2-BACKUP before offensive/SIEM simulations
# ==============================================================================

# ENTER Air-Gap Mode (0 packets leave ether1; 10.10.10.0/24 stays 100% functional)
/ip firewall filter disable [find comment~"LAB-INET-ALLOW"]

# EXIT Air-Gap Mode (Re-enable HTTP/HTTPS/DNS/NTP updates after testing)
# /ip firewall filter enable [find comment~"LAB-INET-ALLOW"]
