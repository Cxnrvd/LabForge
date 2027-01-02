# WiFi Lab

Real access points on USB adapters: open, WEP, WPA2, WPA3, WPS, hidden, MAC filter and Enterprise.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 5 | 13 GB | VMware | Intermediate |

> Needs three USB Wi-Fi adapters: MediaTek for Kali, Realtek RTL8188FU and AltoBeam for the two access points.
>
> You can also [use your own Kali](../own-machine.md) with any adapter that does monitor mode and injection.

## What it covers

- Listening to Wi-Fi and capturing a handshake
- WEP, WPA2, WPA3, WPS and Enterprise weaknesses
- Hidden networks, MAC filters and guest portals
- Evil twin access points
- Seeing Wi-Fi attacks in Wazuh

## Network

![WiFi Lab on the canvas](../../pictures/wifi-lab-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| kali-wifi | 10.71.0.10 | Kali Linux |
| ap-target | 10.71.0.20 | Debian 12 |
| ap-second | 10.71.0.21 | Debian 12 |
| radius | 10.71.0.25 | Debian 12 |
| siem | 10.71.0.30 | Debian 12 |

On Windows, LabForge may move the lab to a VMware network your computer already has. The start of each address then changes, and the last number stays the same.

## Inside the machines

A scan finds the lab's network. This picture was taken with simulated radios.

![A scan finds the lab's network. This picture was taken with simulated radios.](../../pictures/wifi-lab-inside-air.webp)

The guest Wi-Fi page of the lounge.

![The guest Wi-Fi page of the lounge.](../../pictures/wifi-lab-inside-guest-portal.webp)

The RADIUS server.

![The RADIUS server.](../../pictures/wifi-lab-inside-radius.webp)

## In LabForge

Running:

![WiFi Lab running](../../pictures/wifi-lab-running.webp)

After **Run the checks**:

![WiFi Lab proven](../../pictures/wifi-lab-proven.webp)

[All labs](README.md)
