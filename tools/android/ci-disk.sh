#!/usr/bin/env bash
# Only fresh disposable, *GitHub-hosted* Linux machines. Never delete from a checkout,
# runner cache, a self-hosted runner, or the user's disk. Only if space is actually tight.
set -euo pipefail
if [[ ${GITHUB_ACTIONS:-} != true || ${RUNNER_ENVIRONMENT:-} != github-hosted || ${RUNNER_OS:-} != Linux ]]; then
  echo 'Not an ephemeral GitHub-hosted Linux VM; not removing anything.'; exit 0
fi
free_kib(){ df -Pk "${GITHUB_WORKSPACE:?}" | awk 'END { print $4 }'; }
limit=$((28 * 1024 * 1024))
for unused in /usr/share/dotnet /usr/local/.ghcup /opt/ghc /opt/hostedtoolcache/CodeQL; do
  (( $(free_kib) < limit )) || break
  if [[ -d $unused && ! -L $unused ]]; then
    echo "Reclaiming unused preinstalled $unused on this disposable runner."
    sudo -n rm -rf --one-file-system -- "$unused"
  fi
done
df -h "$GITHUB_WORKSPACE"
