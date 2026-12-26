# v1.1 list

Things found during v1 testing that are real but do not block v1. They sit
here until v1 ships.

## Known problems

- React error #418 on `/templates`. Minified hydration error in the
  packaged build when the Templates page first loads. It does not stop
  the gallery from rendering or templates from being used, so it rides
  into v1.

## Deferred

- Item D packs: `frr-router-proven`, `malware-triage`, `caldera-lite` as
  `check_only` packs with a pass run and a fail run each. Not needed for
  v1; moving them in now would shift the release commit the Windows test
  passed on.
