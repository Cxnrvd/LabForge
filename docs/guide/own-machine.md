# Using your own machine in a lab

You can bring your own Kali, or any other machine, into every lab that has a network you can reach.
The lab's Monitor page has a panel called **Connect your own machine** with the exact commands.

## VMware and VirtualBox labs

Nothing has to be chosen at launch. Your VM has to run on the same computer as the lab.

1. Add a second network adapter to your VM and connect it to the network named in the panel.
2. Give that adapter the free address the panel shows.

Your machine is then a real machine on the lab's network. Ping, every kind of scan, and connections
back to your machine all work. The panel also has the commands for a Windows machine, and for joining
it to the lab's domain.

In a lab where the lines between machines are firewall rules (Red Team Range), shut the lab's own
Kali down first. Your machine takes its address.

## Docker labs

Tick **Let my own machine reach this lab** when you launch. LabForge adds one small gateway machine.
Download the key from the panel and open the tunnel with the command it shows.

- TCP and DNS go through. Ping does not, and nmap needs `-sT -Pn`.
- For a connection back to your machine, use the "Let the lab connect back" command in the panel.
- In a lab with a firewall between zones, your machine is allowed what the lab's own attacker is allowed.
- Malware Triage is closed on purpose, so nothing from outside can join it.

## Keep in mind

Leave the lab's own attacker on while you run the checks, because some of them run from there.
Your own machine is not part of the lab: LabForge does not start, stop, snapshot or delete it.
