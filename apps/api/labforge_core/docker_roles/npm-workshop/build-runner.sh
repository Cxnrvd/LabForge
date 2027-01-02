#!/bin/bash
# A small build runner. Every 20 seconds it asks the Git server for new commits, and then installs the
# packages and runs the tests of that project, as the user "builder". Like a real one, it hands its
# secrets to the build as environment variables. They are made up.
set -uo pipefail
api="http://$GIT_HOST:3000/api/v1"
log=/var/log/build-runner.log
state=/home/builder/seen
mkdir -p "$state"
while sleep 20; do
    for repo in $(curl -fsS -m 10 "$api/repos/search?limit=50" 2>/dev/null | jq -r '.data[].full_name'); do
        commit=$(git ls-remote "http://$GIT_HOST:3000/$repo.git" HEAD 2>/dev/null | cut -f1)
        seen="$state/${repo//\//_}"
        [ -n "$commit" ] && [ "$commit" != "$(cat "$seen" 2>/dev/null)" ] || continue
        echo "$commit" > "$seen"
        dir=$(mktemp -d /home/builder/work.XXXXXX)
        if git clone -q --depth 1 "http://$GIT_HOST:3000/$repo.git" "$dir/src" && [ -f "$dir/src/package.json" ]; then
            result=failed
            (cd "$dir/src" && CI=true DEPLOY_TOKEN=lab-deploy-token-not-real NPM_TOKEN="$(cat /home/builder/npm-token 2>/dev/null)" \
                timeout 120 bash -c 'npm install --no-audit --no-fund && npm run test --if-present') > "$dir/output.txt" 2>&1 && result=passed
            jq -cn --arg r "$repo" --arg c "${commit:0:8}" --arg s "$result" --arg o "$(tail -c 400 "$dir/output.txt")" \
                '{app: "build-runner", repo: $r, commit: $c, result: $s, output: $o}' >> "$log"
        fi
        rm -rf "$dir"
    done
done
