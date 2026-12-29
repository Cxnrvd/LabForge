# Kubernetes Attack Range

Kubernetes Goat, with 22 weak spots, on a small k3s cluster.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 3 | 5.5 GB | Docker | Advanced |

## What it covers

- Access rights that are too wide
- Exposed secrets
- Server-side request forgery
- Kubelet and sidecar attacks

## Network

![Kubernetes Attack Range on the canvas](../../pictures/k8s-attack-range-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| k3s | 10.82.30.10 | Ubuntu 22.04 |
| goat-seed | 10.82.30.11 | Ubuntu 22.04 |
| attacker | 10.82.30.40 | Kali Linux |

## Inside the machines

The Kubernetes Goat page that the cluster serves.

![The Kubernetes Goat page that the cluster serves.](../../pictures/k8s-attack-range-inside-goat.webp)

The cluster and everything that runs in it.

![The cluster and everything that runs in it.](../../pictures/k8s-attack-range-inside-cluster.webp)

## In LabForge

Running:

![Kubernetes Attack Range running](../../pictures/k8s-attack-range-running.webp)

After **Run the checks**:

![Kubernetes Attack Range proven](../../pictures/k8s-attack-range-proven.webp)

[All labs](README.md)
