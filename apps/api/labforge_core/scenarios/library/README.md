# Scenarios

A scenario is a timed playbook run against a lab that is already built. It plays the attacker
(and sometimes the users) on a fixed timeline, so every run of the same scenario does the same
things, with no one typing. Its questions have answers computed from the run, which gives
instructors an answer key and a ground-truth timeline for the debrief.

Scenarios are plain YAML. Each step is ordinary shell, run as root inside one lab machine
(through `docker compose exec` for containers, SSH for VMs). There is no AI and no guesswork.

## Seeds

Values such as account names, file names, ports and tokens are drawn from the run's **seed**.
The same seed always gives the same values; a different seed gives different ones. So two teams
running the same scenario on different seeds can't copy answers from each other, and an
instructor can reproduce any team's run exactly from its seed.

## File format

```yaml
id: apache-path-traversal          # must equal the file name
title: Apache path traversal to code execution
difficulty: intro                  # intro | intermediate | advanced
slots:                             # machines the scenario needs
  attacker: {types: [attacker]}
  web: {pack: cve-2021-41773}      # also: role, os_family (linux | windows), types
params:                            # seeded values
  token: {type: hex, length: 12}   # choice, hex, int, word, first_name, surname, test_ip
briefing: "{{ web.hostname }} is behaving oddly."
steps:
  - at: "+30s"                     # offset from the start: +90, +2m, +1m30s, +1h
    name: Reads /etc/passwd
    host: attacker                 # the slot whose machine runs the step
    do: http
    technique: T1190               # MITRE ATT&CK id, shown in the debrief
    expect_regex: "root:"          # the step fails unless its output matches
    with: {url: "http://{{ web.ip }}/icons/.%2e/%2e%2e/%2e%2e/%2e%2e/etc/passwd", raw_path: true}
questions:
  - id: marker
    text: What does the marker file contain?
    answer: "{{ token }}"
    accept: [".*{{ token }}.*"]    # extra accepted answers (regex, case-insensitive)
    points: 2
debrief: "The marker holds {{ token }}."
```

Slot machines are chosen automatically: the first free machine, by hostname, that matches the
slot. A machine "runs a pack" when the pack is attached to it or one of its CVEs resolves to it.
A CVE pack also counts as the product it extends. You can pin a slot to a machine yourself.

Templates see each slot by name (`web.ip`, `web.hostname`, `web.username`, `web.password`),
every seeded value by name, `seed`, and `lab.name`, `lab.cidr` and `lab.domain`.

### Actions

| `do` | `with` | What it does |
|---|---|---|
| `exec` | `command` | runs shell on the slot's machine |
| `http` | `url`, `method`, `headers`, `data`, `user_agent`, `raw_path` | a curl request from the slot's machine; output is the status code, then the body |
| `write_file` | `path`, `content`, `mode` | writes a file on the slot's machine |
| `decoy` | `path`, `content`, `mode` | writes a harmless file that looks suspicious; the debrief labels it "Decoy (harmless)" |
| `send_mail` | `server` (a slot running `lab-mail`), `from`, `to`, `subject`, `body`, `port` | delivers a message over SMTP from the slot's machine |
| `wait_for` | `command`, `interval` | repeats the command until it succeeds, or `timeout` runs out |
| `verify` | | runs the slot machine's pack checks |
| `inject` | `text` | shows a message to the analysts (no machine) |

A failed step stops the run unless it has `continue_on_error: true`. Every step has a
`timeout` (default 60 s). Steps run only on Linux machines and containers for now.

## Running

From the monitor's **Scenario** tab, or through the API:

```
GET  /api/v1/scenarios
POST /api/v1/labs/{id}/scenario/preview   {scenario, seed?, bindings?}   which machine is which, and the timeline
POST /api/v1/labs/{id}/scenario/start     {scenario, seed?, bindings?, time_scale?}
POST /api/v1/labs/{id}/scenario/stop
GET  /api/v1/labs/{id}/scenario           progress (no answers)
GET  /api/v1/labs/{id}/scenario/debrief?fmt=json|markdown   answer key + ground truth (needs the API token)
POST /api/v1/labs/{id}/scenario/grade     {answers: {question_id: text}}
```

`time_scale` stretches or shrinks the timeline: `0.1` runs it ten times faster, for rehearsals.

Extra scenario folders can be added with `LABFORGE_SCENARIO_DIRS` (a JSON list of paths).
Every bundled scenario is compiled and its shell checked with `sh -n` in `tests/test_scenarios.py`.
