#!/bin/bash
# Print one line for every process that gives a full path as its name but runs another program,
# e.g. a shell that calls itself /usr/bin/python3. Read-only: it only looks at /proc.
# It sees processes that run as root, which is what this lab's beacon does.

# The Wazuh agent runs its commands with the group "wazuh". Without CAP_SYS_PTRACE the kernel then
# hides /proc/PID/exe of every other process, so go back to root's own group first.
if [ "$(id -g)" -ne 0 ]; then
    exec setpriv --regid 0 --clear-groups "$0"
fi

for dir in /proc/[0-9]*; do
    exe=$(readlink "$dir/exe" 2>/dev/null) || continue
    exe=${exe% (deleted)}
    IFS= read -r -d '' name <"$dir/cmdline" 2>/dev/null || continue
    claimed=${name%% *}
    [[ $claimed == /* ]] || continue
    [ "$(realpath -m "$claimed")" = "$(realpath -m "$exe")" ] && continue
    echo "process-name-mismatch pid=${dir#/proc/} claims=\"$name\" runs=\"$exe\""
done
exit 0
