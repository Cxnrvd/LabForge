# Your own images

LabForge keeps a user-facing image library at `~/LabForge/images/` (override with
`LABFORGE_DATA_DIR`, for example `D:\LabForge` to keep everything heavy on another drive).
Drop files once and LabForge reuses them on every build:

```
~/LabForge/images/
  isos/            # bootable ISOs (Windows, Kali, Debian...)
  vagrant-boxes/   # .box files; vagrant box add reuses these
  vmware/          # .ova, .ovf, .vmdk, .vmx
  virtualbox/      # .ova, .vdi
  vulnhub/         # Vulnhub challenges, usually .ova or an archive
  docker/          # docker save tarballs for offline docker load
```

Reference an ISO by its bare filename in a node's roles (for example
`custom-iso@windows-2019.iso`) and LabForge resolves it under `images/isos/`. An absolute path
still works for files anywhere else on disk. The Doctor page lists what is present.

**Shortcut for Windows:** if you drop a file called `windows-2019.iso`, `windows-2022.iso`,
`windows-10.iso` or `windows-11.iso` into `images/isos/`, every Windows lab of that version
installs from that file by default, no `custom-iso` role needed. Delete the file to go back to
downloading a fresh ISO.
