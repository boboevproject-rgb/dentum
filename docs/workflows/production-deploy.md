# Production auto-deployment

Only pushes to `production` publish to `dentum.online` automatically. Check the
branch name before making changes in the GitHub editor. A push to the default
branch `ru-locale` runs CI without updating the site.

Each release must pass the full reusable CI workflow in `.github/workflows/ci.yml`.
A newer production push can cancel the previous commit's unfinished tests.
Deployment runs in a separate queue so a push cannot interrupt a backup,
activation, health check or rollback already in progress.

## Publishing an update

1. Switch to `production` in GitHub or run `git switch production` locally.
2. Commit or merge the update into `production` and run `git push origin production`.
3. Follow the **Deploy production** workflow in GitHub Actions. It backs up
   PostgreSQL and storage, builds release-tagged images on the server, updates
   backend/frontend/docs while keeping the existing Docker project and volumes,
   then checks health, readiness, the app, and documentation.

If a container or public health check fails after activation, the workflow
restarts the previous release. The database and Caddy services are not replaced.

## Checking a release

Open the run for the newest commit in **Deploy production**. After CI, the
deployment job checks the current production commit again before connecting
to the server. A superseded run writes a skip notice with both commit IDs.
The successful deployment summary lists the installed release and branch.
Check `/health` and `/health/ready` on the live domain for service availability.

If CI fails, fix the failure and push the corrected commit. For a temporary
connection failure, retry the failed job on the current production commit.
To restore older code intentionally, revert the change in Git and publish the
revert through the same checks.

## GitHub settings

The workflow reads these repository variables and secrets:

| Name | Type | Purpose |
| --- | --- | --- |
| `DENTUM_SSH_HOST` | Variable | SSH host (`dentum.online`) |
| `DENTUM_SSH_USER` | Variable | Deployment SSH account |
| `DENTUM_SSH_PORT` | Variable | SSH port (`22`) |
| `DENTUM_SSH_PRIVATE_KEY` | Secret | Private key used by GitHub Actions |
| `DENTUM_SSH_KNOWN_HOSTS` | Secret | Pinned SSH host key; strict host checking stays enabled |

The workflow can also be started manually from GitHub Actions with the
`production` branch selected; it still runs full CI before deployment. The
deploy job receives the SSH credential only after the reusable CI workflow
succeeds. Publishing new commits to any other branch does not deploy.
