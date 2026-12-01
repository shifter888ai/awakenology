# Phase 10 — Build-time HTML migration plan

**Status: planning and current-main revalidation only. No production cutover, Worker routing change, Wrangler change, or deployment.**

## Objective

Move Awakenology's public-page presentation layer from request-time `HTMLRewriter` processing to complete static HTML generated at build time, following the dependency-free template principle used by ScienceOfOrigin. Preserve the existing site design, page content, metadata, navigation, accessibility, language controls, and dynamic services.

The migration is deliberately separate from the private Editor and dynamic API architecture.

## Current implementation findings

Inspection of the current `main` branch found:

- `worker.js` does more than insert the global header and footer. It also applies SEO metadata and canonical/robots rules, Open Graph defaults, homepage structured data, body classes, language/action navigation, favicon normalization, theme controls, Chinese conversion controls, and selected legacy-link handling.
- The same Worker handles Contact submissions and Turnstile verification, private Editor authentication/session checks, OAuth callbacks, and reviewed publishing APIs.
- `wrangler.jsonc` currently sets `assets.run_worker_first: true`, so the Worker is invoked before static assets are served. A build-time HTML conversion alone will not reduce Worker invocations.
- The repository already contains a static HTML PoC transformer, route inventory, content-integrity checks, browser-parity checks, and an isolated temporary staging builder. The static route allowlist remains empty and report-only.
- Existing PoC documentation explicitly prohibits treating the prototype as production-ready or merging it as a routing change. PR #255 is an older draft PoC and is not a production migration PR.

## Migration sequence

### 1. Revalidate the current source

- Run the existing PoC unit tests and pinned source fixtures against the current `main`.
- Rebuild and audit the complete current public HTML inventory.
- Recheck current live Worker signature parity and browser behavior where the workflow permits.
- Review every failure against current source changes; do not refresh pinned hashes merely to make a test pass.
- Record current route counts, excluded/private paths, and unresolved differences.

### 2. Produce a real build artifact without changing production

- Add a deterministic build command that writes generated pages and required public assets into a disposable `dist/` directory.
- Keep editable source HTML in its existing locations.
- Reuse the existing fail-closed transformer and content-preservation checks; do not introduce a second independent implementation of Worker presentation rules.
- Ensure private Editor/Generator material, internal documents, source scripts, tests, and repository-only files are not exposed as public assets.
- Validate output route parity, local asset references, metadata, canonical URLs, robots directives, Unicode paths, and deterministic rebuilds.
- Keep the current Wrangler asset directory and production Worker behavior unchanged during this phase.

### 3. Separate static delivery from dynamic Worker routes

Only after the generated artifact passes review, prepare a separate routing change.

The intended model is:

- Public pages and ordinary assets are served directly from Cloudflare static assets, without invoking Worker code when an asset matches.
- Worker-first handling remains for the private Editor entry points and protected paths, OAuth/session routes, Contact and Editor APIs, legacy AI Search redirects, and any other path proven to require runtime handling.
- Missing assets continue to reach the Worker so existing 404 and redirect behavior can be preserved.
- Editor-host root and robots behavior must remain protected; do not let a matching static asset bypass authentication or the editor-host robots response.
- The route-pattern list must be derived from a complete Worker route inventory and tested against both public and editor hostnames. Do not assume that a broad wildcard is safe.

Cloudflare's selective `assets.run_worker_first` pattern support can make this separation possible, but the exact patterns and host-specific security behavior must be verified before use.

### 4. Release and rollback gates

Before production activation, require:

1. Current-main source, all-route, content, metadata, and asset checks pass.
2. Generated-versus-live HTTP behavior is compared for representative and edge-case routes, including Unicode, query strings, redirects, missing paths, status codes, cache/security headers, and 404 behavior.
3. Browser checks cover desktop/mobile layouts, theme persistence, Chinese conversion, navigation, return-to-top, images, and accessibility.
4. Private Editor access remains denied when unauthenticated; authenticated Editor, OAuth, publishing APIs, and noindex/cache behavior remain intact.
5. Search, Ask, Contact, Turnstile, and all legacy routes retain their existing behavior.
6. The expected Worker invocation reduction is measured rather than assumed.
7. A known-good production Worker/configuration revision and an executable rollback procedure are recorded and tested.
8. Production activation receives separate explicit approval after the evidence is reviewed.

## Scope of this planning change

This document records the current implementation findings and safe sequence only. It does not modify `worker.js`, `wrangler.jsonc`, public HTML, deployment workflows, DNS, routes, secrets, or production behavior. No merge or deployment is authorized by this document.


## Validation record — 2026-12-01

The integrated build has now completed one successful isolated staging deployment and smoke-test run:

- Main revision tested: `4ffc6d5c81194d49ab21781588e3cb40510971ca` (after the staging smoke-check repair in PR #532; before the two-file hreflang-only PR #533).
- Workflow: [Production static Worker integration and isolated staging #46490298230](https://github.com/shifter888ai/awakenology/actions/runs/46490298230).
- Build: 144 transformed public HTML pages, 4 authenticated Editor files, 368 public/control assets; 517 files total; build SHA-256 `a1e31dd01881d0ff159cf68e42f7a8b25b0138b97d9d96ff90ca4eb67f7bb78e`.
- Isolated staging Worker version: `b0893e22-f351-41a0-bdbc-d50033096aae` at `https://awakenology-production-static-staging.shifter888.workers.dev`.
- Validation and deployment jobs both passed. The post-deployment smoke checker passed all 35 assertions, including public HTML markers and single header/footer, Search/Ask page structure and noindex, robots/sitemap/assets, custom 404 behavior, public Editor/API denial, Contact denial, and the legacy AI Search redirect.
- The subsequent PR #533 main-branch workflows all passed on `5e621182aa0e6948fd671c96aacecf960a50b05a`: Content Integrity Gate, Sitemap route parity, SEO metadata inventory, and Live SEO runtime audit. The SEO audit reports zero high-severity findings; seven lower-priority warnings remain for triage.

### Remaining hard gates — current status

1. **Latest-main isolated staging deployment and rollback rehearsal — prepared, not executed.** The successful staging deployment recorded above predates PRs #533, #535, #537, #538 and #539. Run the manual workflow from current `main`; it now performs deploy, smoke, rollback to the captured prior staging version, version-ID verification, smoke, conditional restoration, and final smoke. The workflow is fail-safe: if the new build fails its initial smoke test, it leaves the prior staging version active rather than restoring the failed build.
2. **Physical iOS Safari — pending.** Use the checklist in `ios-safari-acceptance-checklist.md` on the final restored staging version. Required order: Traditional Chinese (TC), Simplified Chinese (ST), then Dark/Light checks in both variants. Chromium emulation does not satisfy this gate.
3. **Production rollback baseline — not yet independently verified.** Before any production cutover, record the live production Worker version ID, deployment timestamp, and corresponding source/configuration revision from Cloudflare. The latest `worker.js` source commit in Git history is not proof of what is currently deployed. Do not infer the production rollback target from the isolated staging Worker.
4. **Performance and Worker-invocation evidence — pending and not authorized.** The staging configuration still uses `run_worker_first: true`; static HTML generation alone does not reduce Worker invocations. Any routing experiment requires separate approval and measured before/after evidence.

This record does not authorize production routing changes, production deployment, DNS/domain changes, secrets/OAuth changes, or cutover. Production remains untouched.


## Latest validation update — 2026-12-01

After the initial staging record above:

- PR #535 merged three current-main accessibility fixes: two empty duplicate anchors removed from the Links page; 34 decorative Roswell divider images marked with empty alt text and the email at-sign image given `alt="@"`; ten Japanese SoC subsection headings corrected from `h4` to `h3` while retaining their existing visual size and spacing.
- The PR's four checks passed: Content Integrity Gate, full inventory, sitemap parity, and Live SEO runtime audit.
- Current main is `9c0923b8b022876834a41e39571453e1cc9092f0`. Its four push workflows all passed.
- Live SEO audit [#46567630409](https://github.com/shifter888ai/awakenology/actions/runs/46567630409) passed: 155 HTML pages scanned; 2,465 local references checked with zero broken/read errors; 100 live resources sampled (98 pass, 2 redirects, 0 failures); 0 browser-smoke findings; 12 rendered-accessibility routes sampled with 2 findings. Consolidated audit: **0 high-severity findings and 4 lower-priority warnings**, down from 7 warnings before PR #535.

The remaining acceptance gates listed above are unchanged. In particular, the successful staging deployment still predates PR #533 and PR #535; current main must be redeployed to isolated staging before staging acceptance is considered current. Physical iOS Safari and an operational staging rollback rehearsal remain outstanding.


## Rollback rehearsal workflow prepared — 2026-12-01

[PR #537](https://github.com/shifter888ai/awakenology/pull/537) is merged. The isolated staging workflow now retains its existing manual-only deployment gate and, on a confirmed dispatch, is designed to:

1. Capture the currently active staging version ID.
2. Deploy the latest production-shaped build to the isolated Workers.dev staging Worker.
3. Run the integrated staging smoke suite.
4. Roll back to the captured previous staging version, verify the exact active version ID, and rerun the smoke suite.
5. Restore the newly tested version, verify its active version ID, and rerun the smoke suite.

PR validation passed the helper unit tests, staging Worker/configuration integration checks, Wrangler dry-run, full inventory, read-only live HTTP contracts, desktop/mobile Chromium parity, content integrity, sitemap parity, and Live SEO audit. The staging deployment job was skipped on the PR as required. **The rollback rehearsal has been prepared but has not yet been executed.**

To execute it, manually run [Production static Worker integration and isolated staging](https://github.com/shifter888ai/awakenology/actions/workflows/production-static-staging.yml) from `main` with `confirm_staging_deploy=true`. This affects only `awakenology-production-static-staging` on workers.dev. No production Worker, route, custom domain, DNS, secret, or OAuth setting is changed.

## Physical iOS Safari acceptance

The required device checklist is in [iOS Safari acceptance checklist](ios-safari-acceptance-checklist.md). It must be completed against the latest successful staging version after the workflow above finishes. Chromium desktop/mobile parity is useful but does not replace physical Safari testing.


## Latest workflow safety update — 2026-12-01

[PR #539](https://github.com/shifter888ai/awakenology/pull/539) is merged at `c5b453ed98e0b75b9c331faeca6778b2413ec126`. It hardens the staging rollback rehearsal before its first execution:

- The previous staging version is rolled back even when deployment or the new build's initial smoke check fails, provided the previous version was captured.
- Active version verification polls for up to 60 seconds rather than relying on one short delay.
- Smoke checks retry during Cloudflare propagation.
- The new version is restored only if its initial smoke test passed and the previous version was successfully reactivated and verified. A failed new build therefore leaves the prior staging version active.
- PR validation passed 64 unit/integration tests, 9 Worker integration-policy tests, build and Wrangler dry-run, full inventory, read-only runtime contracts, desktop/mobile Chromium parity, content integrity, sitemap parity, and Live SEO audit. The staging deploy job was skipped as required for pull-request validation.

Cloudflare documents that a Worker rollback creates a new 100%-traffic deployment and applies to the Worker's routes and domains. This workflow's config names only the isolated workers.dev staging Worker and has no custom routes; it does not target production. The actual rollback rehearsal still needs to be run against staging.

## Current repository checkpoint

- Main revision: `c5b453ed98e0b75b9c331faeca6778b2413ec126`.
- PR #539 merged; all eight non-deployment checks passed. The isolated staging deployment check was correctly skipped.
- Latest SEO audit remains at zero high-severity findings and four lower-priority warnings; 155 HTML pages and 2,465 local references checked, with zero broken/read errors; 100 live resources sampled, with zero failures; zero browser-smoke findings.
- Production remains untouched. No production deployment, routes, domains, DNS, secrets, or OAuth changes were made.


## Serialized staging deployment guard — 2026-12-01

[PR #541](https://github.com/shifter888ai/awakenology/pull/541) is merged at `8a2fc2cac57bd127462b2e36caf8fe9245147a26`. The isolated staging deployment job now has a dedicated GitHub Actions concurrency group with `cancel-in-progress: false`, preventing overlapping deploy/rollback/restore sequences while leaving validation jobs independent.

- Validation passed 65 unit/integration tests and 10 Worker integration-policy tests.
- Build, Worker integration, Wrangler dry-run, full inventory, read-only runtime contracts, desktop/mobile Chromium parity, content integrity, sitemap parity, and Live SEO checks all passed.
- All eight non-deployment PR checks passed. The staging deployment job was skipped, as expected; no staging or production deployment occurred.
- The manual `confirm_staging_deploy=true` gate remains mandatory.

The next operational action is still to run the staging workflow manually from current `main`. The GitHub connection used for this repository can inspect and manage PRs and read workflow results, but does not expose a workflow-dispatch action; therefore the manual dispatch must be initiated in GitHub Actions. After it completes, continue with the physical iOS Safari checklist. Production cutover remains separately gated and unauthorized.


## Live Cloudflare route/domain isolation guard — 2026-12-01

[PR #543](https://github.com/shifter888ai/awakenology/pull/543) is merged at `284963e662348a1e46058bcc0dd13f22d363f13e`. Before staging deployment, rollback, and restoration, the workflow now makes read-only Cloudflare API calls to verify the actual account-side Worker configuration:

- The exact `awakenology-production-static-staging` Worker script exists exactly once.
- Its attached custom Worker route list is empty.
- The Worker Domains API reports no custom domains attached to that service.
- Missing, duplicate, malformed, failed, or unexpectedly attached route/domain state blocks the corresponding deployment/rollback action.

This closes the gap between the repository's Wrangler configuration and any out-of-band dashboard changes. The preflight uses GET requests only and the existing staging API token/account ID; it does not create, update, or delete Cloudflare resources. The check is deliberately executed only in the manually dispatched staging job, not in PR validation, because PR validation does not receive deployment secrets.

- PR validation passed 79 unit/integration tests and 11 Worker integration-policy tests.
- Build, Worker integration, Wrangler dry-run, full inventory, read-only runtime contracts, desktop/mobile Chromium parity, content integrity, sitemap parity, and Live SEO audit all passed.
- All eight non-deployment PR checks passed; the staging deployment job was skipped as required.
- Main revision after merge: `284963e662348a1e46058bcc0dd13f22d363f13e`.

Cloudflare references: [List Worker Scripts](https://developers.cloudflare.com/api/resources/workers/subresources/scripts/methods/list/), [List Worker Domains](https://developers.cloudflare.com/api/resources/workers/subresources/domains/methods/list/), and [Wrangler rollback behavior](https://developers.cloudflare.com/workers/wrangler/commands/workers/).

The next operational gate remains a manual run of the staging workflow from current `main` with `confirm_staging_deploy=true`. The actual Cloudflare preflight will run at that point. Production remains untouched and requires separate explicit authorization.
