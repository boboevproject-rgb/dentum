# Production auto-deployment

The `production` branch is the only branch that deploys to `dentum.online`.
Every push first runs the full reusable CI workflow in
`.github/workflows/ci.yml`. A deployment starts only after all CI jobs pass.

## Publishing an update

1. Switch to `production` in GitHub or locally.
2. Commit or merge the update into `production` and push it.
3. Follow the **Deploy production** workflow in GitHub Actions. It backs up
   PostgreSQL and storage, builds release-tagged images on the server, updates
   backend/frontend/docs while keeping the existing Docker project and volumes,
   then checks health, readiness, the app, and documentation.

If a container or public health check fails after activation, the workflow
restarts the previous release. The database and Caddy services are not replaced.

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
