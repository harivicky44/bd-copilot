# First OpenCode Prompt — BD_Copilot Continuation

You are continuing an existing application, not starting a new one.

Read `AGENTS.md`, `README.md`, `BD_COPILOT_AUDIT.md` and `OPENCODE_IMPLEMENTATION_ROADMAP.md` before changing code.

## Your first task

Perform a fresh verification of the current repository and prepare the Phase 0 implementation plan. Do not begin a broad rewrite.

1. Confirm the exact folder structure and identify the actual project root.
2. Confirm the Python version and dependency installation state.
3. Run the existing pytest suite and check every frontend JavaScript file with `node --check`.
4. Identify whether Git is initialized and whether `.gitignore` exists.
5. Inspect `.env.example` and confirm that there is no real `.env` or committed API credential. Do not print secret values.
6. Confirm the supplied `bd_copilot.db` is preserved and that tests can run against a separate temporary database.
7. Verify whether the current branch/working tree has user changes; never discard or overwrite them.
8. Compare the current repository against `BD_COPILOT_AUDIT.md` and report any differences.

Then present:

- a concise verification report,
- any baseline regressions,
- the exact files you propose to create/change for Phase 0,
- the commands the user will need to run.

Wait for the user's approval before making Phase 0 changes if this OpenCode session has not been explicitly asked to implement them.

## Development behavior for future tasks

When implementation is authorized, execute one roadmap phase or one clearly scoped task at a time. Before each change, identify the responsible UI module, API client, route, service, model/schema and test. Make the smallest safe modification, update tests, run the checks and report exact outcomes. Preserve the existing StressFree visual design and current FastAPI + vanilla-JavaScript architecture unless there is an approved reason to change it.

Never report hardcoded sample metrics as real. Never label a stub integration as connected. Do not describe template-based Nova responses as LLM output. Do not implement LinkedIn scraping, inbox extraction, auto-connection or auto-messaging; only implement explicit user-triggered capture using permitted capabilities. Do not expose the app with real business/contact data before authentication and authorization are in place.
