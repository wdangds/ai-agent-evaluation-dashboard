# Source this before starting a flow on a fresh GitHub-hosted runner.
# Check the workspace before processing data so a fallback never repeats a flow.
if [[ -n "${PREFECT_API_URL:-}" && -n "${PREFECT_API_KEY:-}" ]] && python - <<'PY'
import os

import requests

try:
    response = requests.post(
        os.environ["PREFECT_API_URL"].rstrip("/") + "/flows/filter",
        headers={"Authorization": "Bearer " + os.environ["PREFECT_API_KEY"]},
        json={"limit": 1},
        timeout=10,
        allow_redirects=False,
    )
except requests.RequestException:
    print("::warning::Could not reach Prefect Cloud. Using runner-local Prefect.")
    raise SystemExit(1)

if response.status_code != 200:
    print(f"::warning::Prefect Cloud returned HTTP {response.status_code}. Using runner-local Prefect.")
    raise SystemExit(1)
PY
then
    echo 'Using Prefect Cloud for this flow.'
else
    unset PREFECT_API_URL PREFECT_API_KEY
    export PREFECT_SERVER_ALLOW_EPHEMERAL_MODE=true
    echo 'Using runner-local Prefect for this flow.'
fi
