# Wind Farm Attack

Two wind farms behind a remote access gateway that still has its first login.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 11 | 9.2 GB | Docker | Advanced |

Follows the attack on Polish energy sites in December 2025. The controllers and the protocol are real, the electricity is simulated, and the gateway is a Linux machine with SSH that stands in for the real product.

## What it covers

- A default login on a gateway (T0822)
- Commands that open the breakers of a substation (T0855)
- Separate office and control networks
- Modbus writes reported by Suricata and Wazuh

## Machines

| Name | Address | System | Part |
|---|---|---|---|
| kali | 10.86.0.100 | Container | Attacker |
| fw-grid | 10.86.10.1 | Container | Firewall between the networks, Suricata |
| vpn-gw | 10.86.10.20 | Container | Remote access gateway |
| wazuh-manager | 10.86.10.50 | Container | Wazuh |
| wazuh-indexer | 10.86.10.51 | Container | Wazuh |
| wazuh-dashboard | 10.86.10.52 | Container | Wazuh |
| wazuh-certgen | 10.86.10.53 | Container | Wazuh |
| wazuh-secadmin | 10.86.10.54 | Container | Wazuh |
| hmi01 | 10.86.20.30 | Container | FUXA control screen |
| rtu-north | 10.86.20.40 | Container | OpenPLC, wind farm north |
| rtu-south | 10.86.20.41 | Container | OpenPLC, wind farm south |

## Connections

| From | To | Port |
|---|---|---|
| kali | vpn-gw | 22 |
| vpn-gw | rtu-north | 502 |
| vpn-gw | rtu-south | 502 |
| vpn-gw | rtu-north | 8080 |
| vpn-gw | rtu-south | 8080 |
| vpn-gw | hmi01 | 1881 |
| hmi01 | rtu-north | 502 |
| hmi01 | rtu-south | 502 |
| vpn-gw | wazuh-manager | 1514 |
| fw-grid | wazuh-manager | 1514 |

[All labs](README.md)
