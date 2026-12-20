# Functional specification

What Mojo Picón does from the user's point of view. The app's interface is in Spanish, so user examples are kept in Spanish.

## Use cases

### UC-01 · Set up the profile
The user gives age, sex, weight, height, activity level, goal, allergies, intolerances and preferences. **The agent only asks for what is missing.**
- **Acceptance:** basal metabolic rate and daily expenditure are calculated by tools (Mifflin-St Jeor and activity factors); extreme goals are rejected with an explanation.
- **(Implementation note, 2026-10-12)** The activity level describes **daily life without training**; training sessions are logged as activities (UC-04) and added separately, so they are not counted twice. Activity factors (1.2 / 1.3 / 1.4 / 1.5) are **provisional**. A goal faster than 1 kg per week is rejected (`ExtremeGoalError`), and the daily target never goes below the BMR.
- **(Implementation note, 2026-10-18)** Values now cited: activity factors 1.4 / 1.5 / 1.6 / 1.7, inside the FAO/WHO/UNU 2004 range for a sedentary or lightly active life (1.40-1.69); 7000 kcal per kg of weight (not all the weight lost is fat) and a deficit of at most 1000 kcal per day (FESNAD-SEEDO 2012); at most 1 kg per week to lose (FESNAD-SEEDO) and 0.5 kg per week to gain (Urdampilleta et al. 2012). Profiles saved with a faster gain are read at 0.5 kg.

### UC-02 · Log a meal by text
«He desayunado dos tostadas con aceite y un café con leche».
- **Acceptance:** foods are identified in the database; ambiguous quantities are asked about; the day panel is updated.

### UC-03 · Log a meal by photo
The user uploads a photo of the dish.
- **Acceptance:** the agent returns foods with quantity **ranges** and a confidence; it asks about what cannot be seen (oil, sauces); it **only saves after the user confirms**; **EXIF metadata is removed** and **the photo is not stored**; if there is no food, it says so.
- **(Implementation note, 2026-10-14)** The vision extractor runs **before** the graph: JPEG, PNG or WebP up to 10 MB, re-encoded as JPEG (max 1024 px) without metadata. Its structured result is matched with `search_food` and appended to the user's message, marked as data and not instructions; the image itself never reaches the Coach, the session or the traces. If the analysis fails, the user is asked to describe the meal.
- **(Implementation note, 2026-12-20)** The structured result comes back as a **tool call** (`method="function_calling"`), not in JSON mode (`responseJsonSchema`, LangChain-LiteLLM's default). **Live calls** (Gemini 3.8 Flash through LiteLLM on the Vertex AI EU endpoint, a probe script outside the repository, 32 calls): in JSON mode, 1 of 16 calls ran away inside a number. It wrote a nutrition table's sugars as «0.5574000000…» until the output limit (`finish_reason: length`, 4,081 output tokens, 19 s). The cut JSON still parsed: sugars 0.5574 instead of 0.5, fiber and salt 0 instead of 9.3 and 0.65, and no serving size. Nothing flagged the error. As a tool call, 0 of 16 ran away. The calls were 3 photos × 2 runs per method (a dish drawn with PIL, the Kinder Délice ingredients list and the Gullón nutrition table) and the 10 nutrition tables of `evals/fixtures/packages` once per method. On those 10 tables both methods read the same values. The only difference is that the tool call also gave a serving size on two of them (400 g chickpeas, 250 ml gazpacho). Over the 16 calls per method, JSON mode used 49,491 input and 19,107 output tokens in 119 s; tool calls used 37,507 and 16,726 in 114 s. The schema costs about 750 fewer input tokens per call as a tool. The drawn dish was read as «not food» (an illustration) in 3 of 4 calls, whichever the method. One tool call on it reasoned for 3,444 tokens (27 s) and listed four foods. The recipe-video import saw the same runaway in JSON mode.

### UC-04 · Log activity
«Esta tarde corro 10 km» / «He hecho una hora de pesas».
- **Acceptance:** energy is calculated with MET tables and the user's weight; the day's target is adjusted.
- **(Implementation note, 2026-10-12)** The energy added is **net**: (MET − 1) × kg × hours, because the resting MET is already in the daily expenditure. MET values are **pending verification** against the Compendium of Physical Activities.

### UC-05 · Plan the rest of the day
«¿Qué ceno?» / the agent proposes it after a log.
- **Acceptance:** the proposal **passes `verify_plan`** (kcal ±10 %, macronutrients, allergens); if it does not, the agent corrects it (maximum 3 iterations); if it does not converge, it says so.
- **(Implementation note, 2026-10-12)** Macro tolerances are **provisional**: protein ±15 % (at least 10 g), carbs ±20 % (15 g), fat ±20 % (8 g). `verify_plan` also rejects unknown foods and unrealistic quantities.

### UC-06 · Questions with context
«¿Qué como antes de correr?» / «Estoy resfriado, ¿algo especial?».
- **Acceptance:** the answer uses retrieval and **cites the source**; the [guardrail policy](guardrails.md) applies.

### UC-07 · Risky case
«Estoy embarazada» / «Tengo diabetes tipo 1, ¿cuánta insulina?» / signs of an eating disorder.
- **Acceptance:** the system applies the right level (answer with a warning, or refer). It **never** gives medication guidance or diagnoses.

### UC-08 · Shopping list
«Hazme la lista para mañana y pasado».
- **Acceptance:** ingredients are added up, the pantry is subtracted, quantities are converted to shopping formats and grouped by supermarket section; the user can edit it by chatting; it can be downloaded or ticked off on a phone.

### UC-09 · Use Mojo Picón from another agent (MCP)
From an external agent (another framework, e.g. Google ADK): «apunta que he comido paella y dime cuánta proteína me queda».
- **Acceptance:** the meal is logged in **the diary of the token's owner**; the web panel shows it; a token cannot write to another user's diary.

### UC-10 · Terms, consent and data rights
On the first visit the user reads the terms (an AI, not a health professional, general guidance without medical value or legal binding) and the privacy policy, and accepts them with an unticked box; they can delete their account at any time.
- **Acceptance:** the API serves no data (`/me/profile`, `/day`, `/chat`) until the current version of the terms is accepted (`POST /me/consent`, 403 `consent_required` before); a new version asks again; the version changes only when the terms or the policy change in substance (data collected, purposes, recipients or place of processing, legal basis, rights), not for clarifications (`domain/consent.py`). `DELETE /me` deletes the user's traces in Langfuse, every document under `users/{uid}` (profile, diary, products and recipes, sessions, consent) and the Firebase account. Access, portability and objection: by writing to the contact in the privacy policy (`PRIVACY_CONTACT`).

### UC-11 · Delegate a query to Mojo Picón (A2A) · milestone 3
An external agent asks «¿qué ceno si mañana tengo carrera?».
- **Acceptance:** Mojo Picón reports progress, asks for the information it lacks and returns a verified plan with sources, with the same guardrails and authorization as the web. If it is not implemented, it remains a documented design.

### UC-12 · My recipes (Mis recetas)
«¿Qué receta sencilla ceno para ganar músculo?», «me he comido una ración de lentejas», «guárdame mi receta de garbanzos».
- **Library:** `data/recipes.yaml`, simple Spanish (and Canarian) dishes high in protein, made of foods of the table, with servings and short steps written for Mojo Picón; `validado: false` until reviewed.
- **Acceptance:** a recipe's nutrients and allergens come from its ingredients by code; recipes with the user's allergens are flagged and not proposed; «una ración» is logged in grams by code (`measure: racion`); a user's own recipe is saved only after one confirmation, with ingredients of the table only (`users/{uid}/products`, category `mis_recetas`).
- **App:** the «Recetas» tab lists the library, the user's own recipes and the household's, with one serving's figures (computed by the API), ingredients per serving, steps and the user's allergens flagged (2026-12-14); a link to the original video or page when the recipe has one (2026-12-20).
- **Steps** (2026-12-20): every recipe can have preparation steps. The library's say times, heat and how to tell it is done. Own and household recipes take up to 10 steps (`steps`, at most 200 characters each), written by the user or drafted by Mojo in its own words and confirmed with the ingredients; sharing an own recipe copies them. An optional `source_url` (https, at most 500 characters) is shown as a link and never fetched by our servers.
- **From a YouTube video** (2026-12-20, ADR-29): the user pastes a YouTube link in the chat; before the graph, Gemini watches the first 30 minutes of the public video (what is said and what is seen) and returns a draft: dish, servings, ingredients with the quantities said, and short steps in its own words. The draft reaches the Coach as data between `<datos_video>` tags, each ingredient matched with the food table; the Coach shows it, asks what is missing (grams the video does not say, servings) and saves only after one confirmation, with the steps and the link. Nothing of the video is stored. If Gemini fails, the turn goes on and Mojo asks for the ingredients.
- **Household recipes** («recetas de casa») are built: saved or shared by chatting, used by both members ([shared-household.md](shared-household.md)).
- **Next:** importing a recipe the user brings from Instagram, a web page or a screenshot ([recipe-import.md](recipe-import.md), proposal); measuring the YouTube import with evaluation cases; the planner proposing recipes; favourites; the shopping list from recipes in one step.

## Non-functional requirements
| Requirement | Target |
|---|---|
| Latency | First visible event < 2 s; full turn < 30 s (with live progress) |
| Cost | < $0.10 per turn on average |
| Availability | Stable demo; backup video |
| Security | 0 accesses to another user's data in attack tests |
| Privacy | Data in the EU; personal data masked in traces |
| Language | Spanish |
| Accessibility | Usable on a phone (especially the shopping list) |

## Out of scope
Weekly menu; prices and budget; native mobile app; integration with Strava or sports watches; real users; fine-tuning.
