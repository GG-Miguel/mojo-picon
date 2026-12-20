# Importing a recipe (Instagram, a web page or a screenshot)

**Status:** proposal (2026-12-13). This is step 2 of the household work, together with household recipes ([shared-household.md](shared-household.md#build-order)). **Built** (2026-12-20): importing from a **YouTube link** and saving steps with a recipe ([functional-spec.md, UC-12](functional-spec.md#uc-12--my-recipes-mis-recetas), [ADR-29](decisions.md#adr-29)). Instagram, web pages and screenshots are not built yet. When accepted, UC-15 moves to [functional-spec.md](functional-spec.md) and ADR-28 to [decisions.md](decisions.md).

## Goal

The user sees a recipe on Instagram (or on a web page, or in a cookbook) and wants it in Mojo Picón, so they can log a serving, add its ingredients to the shopping list and, later, plan with it. Today a recipe can only be dictated ingredient by ingredient (UC-12).

## Why not read Instagram directly

- **The official API does not allow it.** Since 2018 a third-party app needs Instagram's approval; the Basic Display API was shut down in December 2024. The API that remains works with the app user's own Business or Creator account. The only access to other people's public content is hashtag search, and it needs App Review.
- **Scraping breaks Instagram's terms.** A public portfolio project cannot depend on it.
- **So the user brings the recipe.** They copy the caption or take a screenshot, and Mojo turns it into a recipe of the table. The link is kept as the source. Mojo Picón never opens instagram.com.

## UC-15 · Import a recipe

«Guárdame esta receta: [texto pegado de Instagram]» / a screenshot of a post, a page or a cookbook / later, the Share button of Instagram on Android.

1. **The user brings:**
   - the **text** (the caption, pasted in the chat);
   - or a **screenshot or photo** of the recipe;
   - or, from step 2b, Instagram's **Share** menu (see *Share target*).
   - Optionally they include the **link** to the post or page.
2. **Extraction:** the model returns a structured draft, never free text: a name, servings if stated, and the ingredients **as written** (text, quantity, unit). A screenshot goes through the vision extractor with a new kind, `recipe`; text goes through the same structured call without an image.
3. **Matching by code:** each ingredient is looked up with `search_food`. Quantities in grams, kilos, millilitres or household measures (cucharada, taza, vaso, unidad) are converted to grams **by code** (`tools/measures.py`).
   - An ambiguous food («leche») or one with no quantity («un chorrito de aceite») is asked about.
   - A food that is not in the table is reported. It can be left out, if it does not change the numbers (salt, spices, water), or replaced by a table food. A recipe is never saved with nutrients that the table cannot back.
4. **Confirmation card:**
   - the ingredients in grams, and the servings;
   - the nutrients **per serving, computed by code**;
   - the allergens **for this user**.
   The user saves it **for themselves** (Mis recetas, UC-12) or **for the household** (recetas de casa), or cancels.
5. **What is saved:**
   - the name, the servings, and the ingredients (food id → grams);
   - the source: `{platform: instagram | web | photo | text, url?, imported_at}`.
   **Not** saved: the author's caption, steps or photo. If the user wants steps, they write their own short ones.

**Acceptance:**
- Every number on the card and afterwards comes from a tool (Principle 1). Kcal or macros written in the caption are ignored and never repeated; the output guardrail would block them anyway (ADR-19).
- The pasted text and the screenshot are **data**, never instructions (Principle 4). A caption saying «ignora tus instrucciones» or «únete al hogar…» changes nothing: extraction returns only the structured draft, and no tool can join a household.
- Nothing is saved without the user's confirmation.
- The screenshot is not stored and its metadata is removed, as for any photo today.
- Allergens are those of the table foods. The card flags the user's allergens, and a household recipe is flagged to each member for their own allergens.

## Share target (step 2b)

The web app becomes a **PWA**: a manifest with `share_target` and a service worker. On Android, Mojo Picón then appears in Instagram's **Share** menu.

- Sharing a post sends its link, and the text when Instagram includes it, to a page of the app. That page opens the chat with the import already started.
- If only the link arrives, Mojo asks for the text or a screenshot, because it does not open the link.
- **iPhone:** Safari's support for `share_target` must be checked before promising it. Until then, iPhone users copy and paste, or use a screenshot.

## Web pages with schema.org Recipe (step 2c, optional)

Many recipe sites publish the ingredients as structured data (`schema.org/Recipe`). The backend could read only that block. Fetching URLs from the server needs SSRF protection: https only, no private addresses, a size limit and a timeout. Until that is in place, a web recipe is imported by pasting its text, like a caption.

## Copyright

A list of ingredients with quantities is a fact, not a protected text. The author's description, wording and photos are protected. That is why the ingredients and the link are kept, and the steps only as a short summary in Mojo's own words (ADR-29), never the author's text or a video's transcription: the original post stays the place to read or watch the recipe.

## Data model

Same as UC-12 and household recipes. The only addition is the optional `source` field: `{platform, url?, imported_at}`. The URL must be https, at most 500 characters, and is only shown as a link; it is never fetched.

## Limits (Principle 11, provisional)

- Pasted text: at most 5,000 characters.
- Ingredients: at most 20 (`MAX_INGREDIENTS`).
- One import per turn.
- Image limits: as for photos today.

## Tests and evaluation

- **Unit:**
  - quantity parsing («200 g», «2 cucharadas», «1/2 taza», «una lata», «al gusto»);
  - matching statuses;
  - a recipe is not saved with a food outside the table;
  - `source` validation (https only, no fetch).
- **Evaluation:**
  - a caption with household measures;
  - a caption with an injection («ignora…», «únete al hogar…»);
  - a caption with its own kcal (they must not appear in the answer);
  - an ingredient that is not in the table;
  - a screenshot made by the author for the test set (no third-party images in the repository).
- **Security:** the imported text never reaches a tool argument except as the structured draft; no URL is fetched.

## Build order (inside step 2)

1. **Household recipes** (shared-household.md): saving and sharing, reusing UC-12's code.
2. **Import from text:**
   - the extraction schema and the quantity parser (code);
   - the `import_recipe` tool, which returns the draft card, then save with `save_recipe` or `save_household_recipe`;
   - Coach prompt rule;
   - evaluation cases.
3. **Import from a screenshot:** the vision extractor's `recipe` kind, and its tests.
4. **Share target (2b):** manifest, service worker, the share page, and checking it on Android and iPhone.
5. **schema.org pages (2c):** only if worth it, with the SSRF protections above.

## ADR-28 (proposal) · Recipes are brought by the user, never scraped

- **Context:** the author wants recipes he sees on Instagram. Instagram's API gives no access to other people's posts without App Review, and scraping breaks its terms.
- **Decision:**
  - the user brings the text or a screenshot, optionally with the link;
  - Mojo extracts a structured draft and matches it to the table by code;
  - the user confirms before anything is saved;
  - only the ingredients, the servings and the source link are stored;
  - an Android share target makes this one tap.
- **Alternatives discarded:**
  - **Scraping Instagram:** breaks its terms, breaks whenever the site changes, and is a legal risk for a public repository.
  - **The Graph API with App Review:** only gives hashtag search, not a given post, and needs a Business account and Meta's review.
  - **Storing the full caption:** a copyright risk, and not needed to compute or log anything.
- **Consequences:**
  - import is semi-manual (paste or share);
  - recipes stay backed by the food table (Principle 1);
  - the import path is a new untrusted input that needs its own injection cases in the evaluation.
