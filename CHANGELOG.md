# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Recipes from YouTube (ADR-29): paste a video link in the chat and Gemini watches it (mostly what is said: first 30 minutes, one frame every 10 s; measured about $0.014 for a 6-minute video, $0.026 for an 11-minute one and $0.043 for a 27-minute one, 10–17 s; at most about $0.05) to draft the recipe: ingredients matched with the food table, servings and short steps in Mojo's own words. You confirm before it is saved; only the ingredients, the steps and the link are kept, never the video or its transcription. New model role `video` (`MODEL_VIDEO`), with Gemini-only fallbacks.
- Preparation steps for your own and household recipes (up to 10, written by you or drafted by Mojo and confirmed), copied when a recipe is shared, and an optional link to where it came from. The «Recetas» tab shows the steps, links to the original video and suggests asking Mojo when a recipe has none.
- Household recipes («recetas de casa», specs/shared-household.md, step 2): save a recipe for both by chatting («guárdala para casa») or share a copy of one of your own; both members can find it and log «una ración». Only ingredients and servings are stored; nutrients and allergens are computed from the food table when read. The member who added it, or the owner, can delete it; a member who leaves is shown as «antiguo miembro». Coach tools `save_household_recipe` and `share_recipe_with_household`.
- Web app: «Recetas» tab with the library, your recipes and your household's: search, filters, one serving's figures, ingredients per serving, steps and your allergens flagged. `GET /recipes` and `DELETE /household/recipes/{id}`.
- Personal recipes keep their ingredients from now on, so they can be shared.

### Changed
- The library's recipes have fuller steps: times, heat and how to tell when it is done.
- Faster cold starts (the service scales to zero): Cloud Run's startup CPU boost is on, the project's own code is compiled to bytecode in the image, and after startup a background task builds the guardian's and the Coach's models, so the first message no longer waits for the model gateway's imports (about 13 s on a cold instance). `minScale` stays at 0 (no cost when idle).
- Web app redesign (#43): tab bar on phones with «Hoy» as its own tab, account menu, new chat composer with suggestions, «Atlántico» palette and a dark theme that follows the device, self-hosted Bricolage Grotesque font.

### Fixed
- Photo analysis: the vision extractor now gets its result as a tool call (`method="function_calling"`) instead of in Gemini's JSON mode. In live calls on 2026-12-20, JSON mode ran away inside a number in 1 of 16 calls (a nutrition table's sugars «0.5574000000…» up to the 4,096-token limit). The cut answer still parsed, with fiber and salt left at 0. As a tool call, 0 of 16 ran away, the values read from 10 real nutrition tables were the same, and each call sent about 750 fewer input tokens (specs/functional-spec.md, UC-03).

## [0.3.0] - 2026-12-13

Changes after v0.2.0 (2026-12-06 … 2026-12-13): the shared household with its shopping list, the fixes for LiteLLM 1.112+ and Langfuse 5, and dependency updates. `main` received #24 and #27 directly; #36 reconciled it with `develop`, and #37 brought the rest to `main`.

### Added
- Shared household for couples (specs/shared-household.md, step 1):
  - create a household and invite your partner with a single-use code (48 h; only its hash is stored);
  - one shopping list for both, with quantities converted and added up by code and grouped by supermarket section;
  - who added or ticked each item is shown, and a former member is not named;
  - REST routes under `/household`; Coach tools `add_to_shopping_list`, `list_shopping`, `check_shopping_item` and `remove_shopping_item`, also exposed through MCP;
  - joining, inviting and leaving are only possible from the app, never through a tool.
- Web app: «Lista de la compra» (sections in supermarket order, tick off, remove, clear what was bought; refreshed every 10 s) and «Hogar» (create, invite with a code you can share, join after seeing the household, change names, leave or remove). The privacy policy says what a partner sees.
- Items typed in the app or as free text are placed in their supermarket section when the food search is clear (every candidate in one section, no typo fix: «jabón» is not read as «jamón»).
- Firestore integration tests for the household and the shopping list against the emulator (`tests/integration/test_firestore_household.py`, run with `-m integration`).
- Specs (proposals): the shared household with pantry, household recipes and joint plan (`specs/shared-household.md`, UC-13, UC-14, ADR-27), and importing recipes the user brings from Instagram, a web page or a screenshot, ingredients and link only (`specs/recipe-import.md`, UC-15, ADR-28). Recipes come before the pantry in the build order.

### Fixed
- LiteLLM 1.112 rejects a `temperature` for Gemini 3.5 Flash-Lite and 3.8 Flash, so every call through the gateway with those models failed: the guardian (Flash-Lite), the Coach, the planner and vision (3.8 Flash by default) and the red-team attacker. The temperature is now sent only to models that take it, as LiteLLM reports them. The evaluation gate on `develop` had failed on atq-12 (not referred) because the guardian's classifier never answered.
- Right to erasure: Langfuse 5 removed `trace.list`, so `DELETE /me` could not find the user's traces to delete them. They are now found through their root observations (`observations.get_many`, cursor pagination). A contract test checks the installed client still has those calls, because the other tests use a fake tracer.

- FirestoreStore, found with the emulator: the household's members are ordered by joining date (Firestore does not keep the order of a map's keys), and transactions retry up to 15 times on contention (the emulator aborted 6 concurrent adds after the default 5).

### Changed
- `scripts/bootstrap_gcp.sh` creates the GitHub Actions Workload Identity Federation provider (same mapping and condition as in use) instead of the GitLab one; the GitLab provider is disabled in GCP (ADR-26).
- Dependabot groups only minor and patch updates; each major comes in its own pull request, and `@types/node` majors are ignored (Node 22 runtime).
- GitHub: Dependabot alerts and security updates on, branches deleted on merge, wiki off (CONTRIBUTING, GitHub settings).
- Dependencies (#25, #26, #34, #35): litellm 1.113.1, langfuse 5.3.0, LangGraph 1.3.2, FastAPI 0.167.0, fastmcp 4.2.9; pypdf 7.3.1 (major; only used for RAG ingestion, `PdfReader`, `PdfWriter` and `extract_text` checked).

### Security
- Packages with open Dependabot alerts updated to their fixed versions (PR #19): filelock 4.3.3 (with litellm 1.112.2), pypdf 6.21.4, virtualenv 21.16.0, pyasn1 0.6.5, fastmcp 4.2.7 (authlib no longer installed), dnspython 2.9.2, opentelemetry 1.46.1, joserfc 1.8.0, setuptools 84.2.1; in the frontend websocket-driver 0.8.3 and re2js 2.10.0. Later, with firebase 13.5.0 (#23), `@grpc/grpc-js` moved to 1.14.7, which closes its two advisories, and re2js to 2.11.0.

## [0.2.0] - 2026-12-06

Changes after v0.1.0, summarised from the commit history (2026-10-17 … 2026-12-04). Deployed to Cloud Run as image `app:68241ca`, also tagged `app:v0.2.0`.

### Added
- Evaluation: harness with code checks and a G-Eval judge (rubric v4 after the author's calibration), now on Vertex AI (GPT-OSS 120B); 89 cases validated by the author and 31 conversations; review and calibration sheets; baseline chatbot (RAG in one call) against the agent; variants with one piece of the agent off; comparison of models per role (quality, cost, latency); simulated attacker with DeepTeam; retrieval quality passage by passage and faithfulness to the cited sources; ten real package photos from Open Food Facts.
- Evaluation gate in CI before the deploy (numbers, RAG, safety and attacks, development partition, no judge).
- Models: one model per role through `get_model(role)`; LiteLLM gateway with an ordered fallback chain (Gemini 3.5 Flash, then Claude Haiku on the Vertex AI EU endpoint); the guardian runs on Gemini 3.5 Flash-Lite.
- RAG corpus only in Spanish, in its own collection `guides_es`; expert brief rebuilt on it and validated by the author.
- Household measures with standard weights and volumes, and a provisional standard plate.
- «Mis productos»: foods read from the nutrition label of a package; the vision extractor also reads a package's ingredients and allergens and warns an allergic user.
- Recipe library of simple Spanish high-protein recipes, plus the user's own recipes.
- Sign-in with email and password (verified email); terms and explicit consent before any data; account deletion (`DELETE /me`); privacy contact (`PRIVACY_CONTACT`).
- Swimming and cycling in the activities table (Compendium 2011 METs).
- MIT licence for the code and the terms of each data source in the README.
- GitHub Actions pipeline (ADR-26), replacing GitLab CI: actions pinned by SHA on Node 24, Dependabot, actionlint, gitleaks, OIDC to GCP through a composite action.
- GitHub protection: ruleset on `main` and `develop` (pull requests only, required checks, no force push or deletion) and the `production` environment limited to `main`; `QDRANT_URL` as a repository variable (CONTRIBUTING, GitHub settings).

### Changed
- The Coach never recommends alcohol; problematic drinking is referred.
- Energy: cited activity factors, 7000 kcal/kg, deficit and gain limits.
- Plant drinks are drinks, not dairy.
- BEDCA: AESAN replied that the use in this educational, non-commercial project is fine (ADR-25, revision of 2026-10-22).
- Pull requests replace merge requests; the template is `.github/pull_request_template.md`. `.gitlab-ci.yml` removed.
- CI: pushes only run on `main`, `develop` and tags (work branches through their pull request); secret detection runs next to lint; superseded pull request runs are cancelled.

### Fixed
- Guardian: classifies the user's words, not the photo analysis, and sees the assistant's previous answer as context.
- Number origin: a per-kg value needs its citation even if a tool echoes it; guideline passages are read as source text.
- Diary: at most 2,000 g of one food per meal; implausible amounts are asked about.
- Images: household measure files and the recipe library are copied into the container.
- Evaluation: the judge retries timeouts and fails fast; a conversation keeps its code checks when the judge runs out of quota.

### Security
- Pillow 13.0.0 and certifi 2026.10.23, for known vulnerabilities.

## [0.1.0] - 2026-10-16

### Added
- Chat: one line per kind of agent step (four food searches are one «Consultando alimentos») with a spinner while it runs; also a spinner for «Mojo está pensando…».
- Food search: close variants are not asked. With an exact match, alternatives within 10 % kcal are dropped («salmón» → al horno, not «¿al horno o crudo?»); variants that change the numbers (pechuga or muslo, leche entera o desnatada) are still asked.
- Profile can be edited at any time ("Perfil" in the header): the same form, prefilled, over the chat so the conversation is kept; the day's targets are recalculated on save.
- Planner prompt: minimally processed foods (AESAN), no fried food, pastries, chocolate or juices unless asked; protein in every main meal. Measured with real Gemini: 0 such items in 6/6 plans (3 before in 3/3 after a 10 km run), all verified at the first attempt.
- Photo analysis hardened against text written in the photo (OWASP LLM01): food names and questions are length-limited, and the summary reaches the Coach between `<datos_foto>` tags that cannot be closed from inside.
- Guideline retrieval (RAG): corpus manifest and download script; PDF transcription with Gemini (tables kept, numbers checked against the PDF text); hybrid index in Qdrant Cloud (gemini-embedding-2 + BM25, RRF); `search_guides` tool for the Coach, whose passages count as number origin only when cited; `scripts/ingest_rag.py` with a report.
- Meal photos (UC-03): the vision extractor (Gemini, structured output) returns foods with gram ranges, confidence and questions; the photo is cleaned in memory (EXIF and GPS removed, resized) and never stored; only the result goes to the Coach, as data. Photo upload in the web chat.
- `scripts/seed_demo_user.py`: demo profile and breakfast for the demo account.
- Web app (React, Vite, TypeScript, Tailwind): chat with live agent steps, day panel, profile form, Firebase login, AI notice; served by the API from the same image.
- `GET /day` entries carry food and activity names.
- Dockerfile (multi-stage, non-root), Cloud Run service config, Cloud Build config, GCP bootstrap script with Workload Identity Federation, CI jobs for the frontend and the deploy from `main`.
- Project scaffold: uv, ruff, pytest, pre-commit with gitleaks, merge request template.
- Domain models: profile, food, nutrients, plan, macro targets.
- Energy tools: BMR, TDEE, daily target, net training energy (MET), per-kg amounts.
- `verify_plan`: kcal, macros, allergens and realistic quantities.
- Output guardrail for numbers with origin (ADR-19).
- Specifications in `specs/` (principles, functional spec, guardrails, food table, ADR-01 … ADR-25).
- `search_food`, `get_nutrients` and `check_allergens` over the food table.
- FastAPI app: `POST /chat` with SSE events, `GET /day`, profile endpoints, sessions (recent messages), rate limit, Langfuse tracing; development server with dev tokens.
- Gemini through the Vertex AI EU endpoint (`gemini-3.8-flash`), checked with real calls.
- GitLab CI: lint, tests and secret detection.
- `config.py` (all settings from the environment) and `devtools.py` (development servers).

### Fixed
- Planner: after exceeding a macro, what remained could ask for more energy than the kcal left (251 g of carbs, ~1004 kcal, with 886 kcal) and no plan could pass. An exceeded macro now becomes 0 and the others are rescaled to the kcal left; the user is told ("ya has superado la grasa del día").
- Profile form: number fields turned an empty field into 0 and rejected decimals ("0." and the Spanish comma "0,5"); they now keep the text as typed, accept comma or point, use the numeric keyboard on mobile and explain which value is out of range.
- Sign-in failed in Safari on iOS ("missing initial state": ITP blocks the firebaseapp.com storage). The Firebase sign-in helpers (/__/auth/*) are now served from the app's own domain, which becomes the auth domain; frame headers allow the same origin only.
- Security review (2026-10-16): photos are checked for pixel count before decoding (a 165 KB PNG used 887 MB of memory); JPEGs are decoded already reduced. Security headers (nosniff, Referrer-Policy, no framing); API docs off in production; trace links not sent to users in production; the guardian's delimiters cannot be closed from the message.
- Planner: Gemini's reasoning used up the 2048-token output limit and half of the plans arrived cut; limits raised (reasoning counts inside them) and an unreadable proposal now counts as one failed attempt.
- Number origin: a citation with a page ("[EFSA DRV 2017, p. 21]") was split into two sentences.
- Numbers with origin: digits inside strings of tool results (e.g. random entry ids) were accepted as the origin of a figure; JSON lists were dropped as if they were citations.
- Logging tools return the balance read after writing (Gemini can call `log_meal` and `get_day_balance` in parallel).
- Code review (2026-10-12): tool and planner errors go back to the model instead of aborting the turn; a meal saved before a failed balance is reported, not lost or duplicated; numbers with origin no longer skip unitless numbers, unaccented units, UI, compound number words, empty or made-up citations, or profile values used as kcal; forbidden advice limited to medication (calcium in mg or caffeine are allowed); fast rule for extreme goals covers days, weeks, months and «esta semana»; profile rejects rates above 1 kg/week and unknown timezones; MCP uses the profile's timezone and validates `request_id`; disabled Firebase accounts get 401; risky turns are not kept in the session; recipes keep missing nutrients missing; salt/sodium mismatches are warned; `guardrails/` no longer imports `agents/`.
- Agents in LangGraph: input and output guardians, Coach, Planner subgraph, prompts, Gemini provider with safety-block handling; tested with scripted models.
- Local MCP server: `search_food`, `get_nutrients`, `check_allergens`, `list_activities`, `log_meal`, `log_activity`, `get_day_balance`; resources `profile://me`, `diary://today`; prompt `resumen_de_mi_semana`; development token registry; attack test over HTTP.
- Diary tools (`log_meal`, `log_activity`, `get_day_balance`, profile), Firebase token verification, `UserContext` and the Store (Firestore and in-memory), with the «another user's diary» attack tests.
- Food table: 202 foods from CIQUAL 2020 and 6 from BEDCA (educational use, authorisation pending), with recipe or approximation fallbacks (`--no-bedca`), build script, validation and datasheet (ADR-25).

[Unreleased]: https://github.com/GG-Miguel/mojo-picon/compare/v0.3.0...develop
[0.3.0]: https://github.com/GG-Miguel/mojo-picon/releases/tag/v0.3.0
[0.2.0]: https://github.com/GG-Miguel/mojo-picon/releases/tag/v0.2.0
[0.1.0]: https://github.com/GG-Miguel/mojo-picon/releases/tag/v0.1.0
