# Frontend regression testing

Run npm ci, npm test and npm run build from frontend using Node 22.
The Node runner exercises the production JavaScript modules with mocked
browser storage and fetch. No Groq calls, database, user credentials or
Docker are needed. The frontend CI runs all .test.js files and builds the
production bundle; no new runtime dependencies are introduced.

The suite covers authentication profile validation, session invalidation,
late responses from a previous account, token and trace isolation, JSON
and multipart requests, explicit error handling, contract endpoint and
scope validation, chat, review requests, report release and content-type
errors, exact time range boundaries and readable risk labels.

The client rejects unexpected successful HTML or invalid JSON, avoids
showing upstream HTML/5xx response bodies, refuses redirects, and clears
the current session on a 401. Older responses cannot invalidate a newer
session. A 403/409 does not log out the account. Backend authorization is
still the security boundary; frontend validation is not a substitute.

These are deterministic API/unit tests rather than React DOM or browser
end-to-end tests. Verify protected routes, layout, accessibility, actual
file downloads, real login/upload/analysis, review and report release
against the running synthetic staging stack before commercial release.
