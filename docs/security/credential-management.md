# Credential handling and incident response

Use private backend runtime configuration only. Copy `backend/.env.example` to
`backend/.env` for local development or the localhost Docker demonstration.
Supply actual credentials outside Git. In a deployed environment, inject them
through the platform's protected secret store as environment variables; do not
bake them into an image, build argument, frontend variable or repository file.
Restrict access to the local file and Docker daemon. Docker environment values
are visible to operators with container inspection access.

Generate a unique signing secret per environment (64 random hex characters is
recommended). For example, on a trusted terminal, run
`python -c "import secrets; print(secrets.token_hex(32))"` and copy the result
privately to the secret store. Do not paste the output into tickets or chat.

## If credentials have been shared or committed

1. Revoke and replace the exposed Groq key; review provider usage.
2. Reset the exposed administrator password through authorized User management;
   review account and audit records. Revoke any exposed development API keys.
3. Rotate the JWT signing secret across the deployment and restart all backend
   processes. Previously signed JWTs will no longer authenticate.
4. Rotate MongoDB credentials if exposed and review database access logs.
5. Update the private deployment configuration and restart/recreate the backend.
   Verify login, database readiness, contract analysis and audit records.
6. Restrict or redact any reports, artifacts, logs or backups containing values.
   Check all Git refs, forks and clones for exposure. Coordinate any necessary
   history rewrite with the repository owner; removing a file from the current
   branch is not revocation and does not erase earlier copies.

## Prevent recurrence

Run `python scripts/check_tracked_secrets.py` after staging changes and before
committing. CI performs the same check on pushes and pull requests to main.
The check rejects tracked private dotenv files, nonempty sensitive dotenv
template fields, and selected high-confidence credential patterns. It does not
replace a comprehensive scanner covering repository history, provider alerts,
images, artifacts and secrets with arbitrary formats. Enable organization-level
secret scanning and push protection where available.

Never include credential values in issue reports or automated testing fixtures.
Do not put backend credentials into frontend Vite configuration.
