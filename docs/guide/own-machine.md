# Using your own machine in a lab

You can use your own Kali, or any other machine, in place of the one a lab brings. Tick
**Use my own machine** when you launch. The lab's own attacker is then not built at all, which saves
its memory, and your machine gets its address. Once the lab is up, its Monitor page has a panel
called **Connect your own machine** with the exact commands.

## VMware and VirtualBox labs

Your VM has to run on the same computer as the lab.

1. Add a second network adapter to your VM and connect it to the network named in the panel.
2. Give that adapter the address the panel shows.

Your machine is then a real machine on the lab's network. Ping, every kind of scan, and connections
back to your machine all work. The panel also has the commands for a Windows machine, and for joining
it to the lab's domain.

Some checks of a lab run from the attacker's side. Without the lab's own attacker, the panel gives you
those checks as a small script to run on your machine. Run it with `sudo`. It needs the tools Kali comes with.

If you launched with the lab's own attacker and want to add a machine later, the panel is there too
and shows a free address.

## Docker labs

LabForge adds one small gateway machine, at the address of the lab's attacker. Download the key from
the panel and open the tunnel with the command it shows.

- If the connection test gets no answer on Windows, its firewall may be blocking the gateway's port.
  The panel has the command that allows it, and the one that removes the rule afterwards.
- TCP and DNS go through. Ping does not, and nmap needs `-sT -Pn`.
- For a connection back to your machine, use the "Let the lab connect back" command in the panel.
- In a lab with a firewall between zones, your machine is allowed what the lab's own attacker is allowed.
- The checks still run from LabForge. The gateway runs the ones the attacker would have run.

## Labs where it differs

- **WiFi Lab:** your machine needs its own USB Wi-Fi adapter that can do monitor mode and packet
  injection on 2.4 GHz. Hand it to your VM in VMware (VM, Removable Devices). The panel has the command
  that installs the tools. The two access points still need their adapters on the computer with the lab.
  A Kali on another computer near the access points can attack the Wi-Fi too.
- **Malware Triage:** it is closed on purpose, so nothing from outside can join it.
- **Fake CAPTCHA:** the lab's Kali is also the web server of the fake page. With your own machine, that
  is your job: put the page on port 80 of your machine.

Your own machine is not part of the lab: LabForge does not start, stop, snapshot or delete it.
