# Contributing

Rules for working in this repository, for people and for the AI coding assistant (whose instructions are in [`CLAUDE.md`](CLAUDE.md)).

## Branches

| Branch | Use | Protection |
|---|---|---|
| `main` | Production; every push is deployed to Cloud Run after the evaluation gate | Protected (GitHub ruleset): pull requests only, with green CI; no force push or deletion |
| `develop` | Integration; runs the evaluation gate (there is no staging deploy) | Protected (GitHub ruleset): pull requests only, with green CI; no force push or deletion |
| `feat/<task>` · `fix/<task>` · `docs/…` · `chore/…` | Day-to-day work | Short-lived (hours or a few days) |

## Commits

- **Conventional Commits:** `type(scope): description`. Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`, `perf`, `security`.
- Small and atomic: one logical change per commit, tests included. Every commit leaves the project working.
- Reference the issue when there is one (`Refs #12`).
- Commits are authored by the project author, without a `Co-Authored-By` line. The use of the AI assistant is acknowledged in the master's report.
- **Backdated commits are allowed** to record when work was actually done: set both `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE`. Never in the future, never earlier than the parent commit, and only on commits not yet pushed. Squash merges get the merge date.
- Language: English for commits, code, comments and technical docs; Spanish for the app's interface.

## Pull requests

- Every change to `develop` or `main` goes through a pull request, using the template (`.github/pull_request_template.md`).
- Requirements: green CI (lint, tests, secret detection; on `main`, also the evaluation), reviewed by the author if written by the assistant, specs and docs updated if behaviour changes.
- Squash when merging work branches.

## CI/CD changes

- The pipeline is `.github/workflows/ci.yml` (ADR-26). Validate every change with actionlint before pushing: `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12 -color`. The `actionlint` job checks it again in CI. Valid YAML can still be an invalid workflow.
- Pin every third-party action by full commit SHA, with the version in a comment (`uses: owner/action@<sha> # v1.2.3`). Dependabot proposes the updates weekly.
- Jobs that reach GCP use the composite action `.github/actions/gcp-auth` (OIDC → Workload Identity Federation, no keys) and need `permissions: id-token: write`. The provider only accepts this repository on `main`, `develop` or a tag, so those jobs cannot be tried from a work branch.

## Secrets

- Never in the repository: API keys, tokens, passwords, `.env`, service-account credentials.
- `.env.example` lists variable names only. Real values: Secret Manager (Cloud Run), GitHub Actions repository variables (non-secret configuration) and secrets of the `production` environment.
- Four barriers: `.gitignore`, pre-commit with gitleaks, gitleaks in CI, and GitHub secret scanning with push protection.
- If a secret leaks: revoke and rotate it first, then clean the history.

## Before making the repository public

- [ ] AESAN has authorised the use of BEDCA data, **or** `data/foods.csv` has been rebuilt with `uv run --group data python data/build_foods.py --no-bedca` (no row with source BEDCA). Check the whole history too: earlier commits of `foods.csv` with BEDCA rows are also published.
- [x] A licence has been chosen and added (MIT for the code; data terms in the README).
- [x] Secret scan of the whole history (22 Oct 2026: no keys, tokens or credential files in any commit).

## Local checks

```bash
uv run pre-commit install
uv run ruff check . && uv run ruff format --check .
uv run pytest
```
