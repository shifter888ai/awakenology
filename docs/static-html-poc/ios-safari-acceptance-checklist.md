# Physical iOS Safari acceptance checklist

**Target:** the isolated staging URL only:  
`https://awakenology-production-static-staging.shifter888.workers.dev`

**Precondition:** first complete the manually dispatched staging deploy, rollback, restore, and smoke-test workflow from Phase 10. Record the final restored staging version ID before testing.

This checklist requires a physical iPhone running Safari. Do not substitute Chromium emulation or an embedded in-app browser.

## Device record

- iPhone model:
- iOS version:
- Safari version:
- Date/time (Japan local):
- Staging Worker version ID:
- Orientation(s) tested: portrait / landscape

## Required sequence

- [ ] Open the staging homepage in Safari and confirm it loads without horizontal scrolling or clipped content.
- [ ] Open the Chinese TOC and select **Traditional Chinese (TC)**.
- [ ] Switch to **Simplified Chinese (ST)** and confirm the script changes correctly.
- [ ] With ST selected, switch **Dark → Light**.
- [ ] Switch back to **Traditional Chinese (TC)** and repeat **Dark → Light**.
- [ ] Refresh after each final theme/language combination and confirm the selected content and theme remain visually correct.
- [ ] Check header, language navigation, Search/Ask links, footer, floating controls, and return-to-top behavior.
- [ ] Open representative English, Japanese, and Chinese articles; inspect headings, paragraph flow, images, links, and page width.
- [ ] Check browser back/forward navigation and return to the TOC.
- [ ] Open Search and Ask pages; confirm controls are visible, keyboard focus/input is usable, and nothing is obscured by the iOS keyboard. Avoid repeated AI requests.
- [ ] Open a nonexistent route and confirm the custom 404 page renders.
- [ ] Open the legacy `/ai-search/` route and confirm it redirects to `/search/`.
- [ ] Repeat key layout checks in landscape orientation.

## Record results

- Overall: PASS / FAIL
- Failed checklist item(s):
- Observed issue and exact URL:
- Screenshot(s) or short recording:
- Notes:

Do not proceed to production routing, deployment, DNS, domain, secret, or OAuth changes as part of this test. Any production cutover requires separate explicit approval after all acceptance gates are complete.
