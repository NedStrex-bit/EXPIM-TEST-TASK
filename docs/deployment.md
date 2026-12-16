# Vercel deployment status

- Project: `expim-analytics-demo`, workspace `mskazakevich` (Hobby).
- Production: https://expim-analytics-demo.vercel.app
- Deployment: `dpl_51QLCXbN6p9xnTDN8LQTbkx6wUvo`, READY.
- Immutable URL: https://expim-analytics-demo-knu0vfh4e-mskazakevich.vercel.app
- Runtime: Python 3.12, Vercel Functions.
- Persistent database: Turso Cloud `expim-demo-db`, Starter ($0/month), region `iad1`.
- Database variables connected to production, preview and development.

## Verification

The database was initialized from a clean seed, without reading the local user
SQLite file. Revenue is 6,900 RUB, FIFO cost 4,000 RUB, expenses 1,290 RUB,
profit 1,610 RUB, inventory value 2,800 RUB.

Real cloud transaction checks passed: a temporary expense changed profit;
rollback restored the original report. An excessive return was rejected without
saving invalid data. The seed remains unchanged after these checks.

Vercel runtime logs confirm successful HTTP 200 responses for `/api/report` on
the production alias and immutable deployment. Deployment metadata confirms READY
and the production alias assignment. An isolated browser was unavailable, so no
final visual inspection was completed.

Local validation: 31 Python tests and 4 JavaScript tests pass, including cloud
protocol behavior, initialization, connection retry boundaries and rollback.

## Maintenance

Secrets are server-side environment variables and excluded local env files.
SQLite files and tests are excluded from deployment uploads. Initialization
refuses to modify a nonempty database; do not rerun it as an update procedure.
Deploy code changes with `vercel deploy --prod --scope mskazakevich`.

All visitors share the demo database. Company use requires authentication and
access controls described in `operations.md`.

## Global agent setup

Vercel CLI 69.4.0 is installed and authenticated. Official plugin setup could not
inspect Codex plugins, so the official `vercel-labs/agent-skills` pack was installed
as the documented fallback. Vercel MCP is configured at
`https://mcp.vercel.com` and OAuth login completed. MCP tools require a client
refresh to appear; deployment and team verification used the CLI.
