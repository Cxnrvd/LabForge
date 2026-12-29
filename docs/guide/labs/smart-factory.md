# Smart Factory

Two OpenPLC controllers, a control screen and cameras, behind a firewall that watches Modbus.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 13 | 10 GB | Docker | Advanced |

## What it covers

- Reading and changing controller values over Modbus
- Separating office and factory networks
- Seeing Modbus writes with Suricata and Wazuh

## Network

![Smart Factory on the canvas](../../pictures/smart-factory-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| redteam | 10.50.0.100 | Kali Linux |
| fw-itot | 10.50.10.1 | Ubuntu 22.04 |
| eng-ws01 | 10.50.10.20 | Ubuntu 22.04 |
| wazuh-manager | 10.50.10.50 | Ubuntu 22.04 |
| wazuh-indexer | 10.50.10.51 | Ubuntu 22.04 |
| wazuh-dashboard | 10.50.10.52 | Ubuntu 22.04 |
| wazuh-certgen | 10.50.10.53 | Ubuntu 22.04 |
| wazuh-secadmin | 10.50.10.54 | Ubuntu 22.04 |
| hmi01 | 10.50.20.30 | Ubuntu 22.04 |
| plc-boiler | 10.50.20.40 | Ubuntu 22.04 |
| plc-conv | 10.50.20.41 | Ubuntu 22.04 |
| cam-floor1 | 10.50.30.10 | Ubuntu 22.04 |
| cam-floor2 | 10.50.30.11 | Ubuntu 22.04 |

## Inside the machines

The control screen of the factory floor.

![The control screen of the factory floor.](../../pictures/smart-factory-inside-hmi.webp)

The same screen during the attack: the boiler is far too hot and the alarm is on.

![The same screen during the attack: the boiler is far too hot and the alarm is on.](../../pictures/smart-factory-inside-hmi-alarm.webp)

OpenPLC on the boiler controller.

![OpenPLC on the boiler controller.](../../pictures/smart-factory-inside-plc-boiler.webp)

OpenPLC on the conveyor controller.

![OpenPLC on the conveyor controller.](../../pictures/smart-factory-inside-plc-conv.webp)

The picture of a factory camera.

![The picture of a factory camera.](../../pictures/smart-factory-inside-camera.webp)

The Wazuh dashboard after the attack.

![The Wazuh dashboard after the attack.](../../pictures/smart-factory-inside-wazuh-hunting.webp)

The write that does it, in Wireshark: one command to the boiler controller.

![The write that does it, in Wireshark: one command to the boiler controller.](../../pictures/smart-factory-inside-wireshark.webp)

The alert for the write to the controller, opened.

![The alert for the write to the controller, opened.](../../pictures/smart-factory-inside-alert-modbus.webp)

## In LabForge

Running:

![Smart Factory running](../../pictures/smart-factory-running.webp)

After **Run the checks**:

![Smart Factory proven](../../pictures/smart-factory-proven.webp)

[All labs](README.md)
