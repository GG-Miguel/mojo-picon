# Contributing

Rules for working in this repository, for people and for the AI coding assistant (whose instructions are in [`CLAUDE.md`](CLAUDE.md)).

## Branches

| Branch | Use | Protection |
|---|---|---|
| `main` | Production; every push is deployed to Cloud Run after the evaluation gate | Protected: pull requests only, with green CI; no force push or deletion ([GitHub settings](#github-settings)) |
| `develop` | Integration; runs the evaluation gate (there is no staging deploy) | Protected: pull requests only, with green CI; no force push or deletion ([GitHub settings](#github-settings)) |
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
- Open review threads must be resolved before merging. No approval count is required: the author is the only maintainer and reviews every pull request, the assistant's included, before merging.

## CI/CD changes

- The pipeline is `.github/workflows/ci.yml` (ADR-26). Validate every change with actionlint before pushing: `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12 -color`. The `actionlint` job checks it again in CI. Valid YAML can still be an invalid workflow.
- Pin every third-party action by full commit SHA, with the version in a comment (`uses: owner/action@<sha> # v1.2.3`). Dependabot proposes the updates weekly.
- Jobs that reach GCP use the composite action `.github/actions/gcp-auth` (OIDC → Workload Identity Federation, no keys) and need `permissions: id-token: write`. The provider only accepts this repository on `main`, `develop` or a tag, so those jobs cannot be tried from a work branch.

## GitHub settings

Settings that live in GitHub, not in the repository. Configured on 2026-12-04 (ADR-26); keep this section in step with them.

- **Ruleset `main and develop`** (Settings → Rules → Rulesets), active on `refs/heads/main` and `refs/heads/develop`, with no bypass (administrators included):
  - changes only through a pull request; 0 approvals required; review threads must be resolved;
  - required status checks from GitHub Actions: `lint`, `actionlint`, `frontend`, `secret-detection`, `test` (the branch does not have to be up to date with the base);
  - no force push (`non_fast_forward`) and no deletion.
  - `eval-gate`, `deploy` and `release-image` are not required checks: they only run after the push to `develop`, `main` or a tag.
  - In an emergency the ruleset can be disabled and enabled again from the same page; record why in the pull request that follows.
- **Environment `production`** (Settings → Environments): deployments only from the branch `main` (deployment branch policy). It holds the secrets `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN` and `VITE_FIREBASE_APP_ID`, which only the `deploy` job receives. `VITE_FIREBASE_AUTH_DOMAIN` is the app's own domain (the Cloud Run host, e.g. `mojo-picon-….run.app`, without `https://`), not `<project>.firebaseapp.com`: the app serves `/__/auth/*` itself (`api/auth_proxy.py`) so the Google sign-in stays first-party. With `firebaseapp.com`, Chrome and Safari block the sign-in's storage and the Google login does not finish (seen on 2026-12-13). After changing a secret, re-run the `deploy` job of the last `main` run: it rebuilds the image and deploys it by digest.
- **Repository variables** (Settings → Secrets and variables → Actions → Variables; configuration, not secrets): `GCP_PROJECT_ID`, `GCP_REGION`, `GCP_BUILD_BUCKET`, `GCP_WIF_PROVIDER`, `GCP_DEPLOY_SA`, `GCP_EVAL_SA`, `QDRANT_URL`. Without `GCP_WIF_PROVIDER` the jobs that reach GCP are skipped; without `QDRANT_URL` the evaluation gate fails on purpose.
- **Security:** secret scanning and push protection are on; Dependabot alerts and security updates are on; Dependabot version updates come from `.github/dependabot.yml`.
- **Repository:** branches are deleted when their pull request is merged; the wiki is off (documentation lives in the repository).

## Dependency updates

- Dependabot opens weekly pull requests into `develop`: minor and patch updates grouped per ecosystem, each major update on its own.
- A green CI is not enough for a major: unit tests use fakes for Langfuse, Firestore, Firebase and the models. Read the release notes, check every call the project makes to that library (e.g. `src/mojo_picon/observability.py` for Langfuse) and say in the pull request how it was checked. To skip a major, close its pull request.
- `@types/node` stays on the major of the Node runtime (Node 22 in the Dockerfile and CI); Dependabot ignores its majors.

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
