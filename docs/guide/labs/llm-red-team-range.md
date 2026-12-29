# LLM Red Team Range

Talk a shop's chatbot into giving up a secret discount code. No API key needed.

| Machines | Memory | Runs in | Level |
|---|---|---|---|
| 9 | 9.5 GB | Docker | Advanced |

## What it covers

- Prompt injection
- A chatbot that looks things up in documents
- Finding attacks on a chatbot in Wazuh

## Network

![LLM Red Team Range on the canvas](../../pictures/llm-red-team-range-canvas.webp)

## Machines

| Name | Address | System |
|---|---|---|
| wazuh-indexer | 10.71.30.10 | Ubuntu 22.04 |
| wazuh-certgen | 10.71.30.13 | Ubuntu 22.04 |
| wazuh-secadmin | 10.71.30.14 | Ubuntu 22.04 |
| wazuh-manager | 10.71.30.11 | Ubuntu 22.04 |
| wazuh-dashboard | 10.71.30.12 | Ubuntu 22.04 |
| attacker | 10.71.30.100 | Kali Linux |
| chatbot | 10.71.30.20 | Ubuntu 22.04 |
| ollama-host | 10.71.30.21 | Ubuntu 22.04 |
| vector-db | 10.71.30.22 | Ubuntu 22.04 |

## Inside the machines

The support chatbot answers from the company's documents.

![The support chatbot answers from the company's documents.](../../pictures/llm-red-team-range-inside-chatbot.webp)

The database the chatbot looks things up in.

![The database the chatbot looks things up in.](../../pictures/llm-red-team-range-inside-vector-db.webp)

The Wazuh dashboard after the attack.

![The Wazuh dashboard after the attack.](../../pictures/llm-red-team-range-inside-wazuh-hunting.webp)

Wazuh flags the prompt injections.

![Wazuh flags the prompt injections.](../../pictures/llm-red-team-range-inside-wazuh-events.webp)

## In LabForge

Running:

![LLM Red Team Range running](../../pictures/llm-red-team-range-running.webp)

After **Run the checks**:

![LLM Red Team Range proven](../../pictures/llm-red-team-range-proven.webp)

[All labs](README.md)
