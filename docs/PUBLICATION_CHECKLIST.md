# Public website and Twilio submission checklist

Last reviewed: August 18, 2026 UTC

## Current status

**Published and verified.** The source pages and SMS implementation are aligned, the real Twilio number and monitored support email are configured, and all public resources passed live HTTPS verification.

Repository: `https://github.com/amcowden97/project-whack-a-mole`

Pages origin: `https://amcowden97.github.io/project-whack-a-mole/`

| Check | Status | Evidence or remaining action |
|---|---|---|
| Landing CTA content | Verified live | Project name, START, phone number, exact frequency, rates, HELP, STOP, and both policy links are above the fold. |
| Privacy Policy content | Verified live | Collection, use, mobile-data non-sharing, frequency, rates, HELP, STOP, and contact sections are present. |
| Terms content | Verified live | Service, frequency, HELP, STOP, carrier disclaimer, rates, liability, and contact sections are present. |
| SMS implementation alignment | Verified | Brand, START/YES enrollment, frequency, HELP/STOP, and policy URLs are configuration-backed. Tests enforce the 320-character limit for opt-in and HELP messages. |
| Real campaign number | Ready in source | `+18155975338` / `+1 (815) 597-5338` is consistent across the site, environment example, and campaign worksheet. |
| Monitored support contact | Ready in source | `am.cowden.97@gmail.com` is consistent across the site and environment example. |
| Public repository | Verified | `amcowden97/project-whack-a-mole` is public with `main` as its default branch. |
| GitHub Pages | Verified | GitHub reports `main` → `/docs`, legacy branch deployment, status `built`, and HTTPS enforcement enabled. |
| Public URL checks | Verified | Landing, Privacy, and Terms each returned HTTP 200 over HTTPS without authentication. |
| Live screenshot | Verified | `campaign-assets/opt-in-page.png` was captured from the deployed landing page at 1440 × 1200 and visually inspected. |

## Publication procedure

1. Confirm the monitored email, real display number, and planned Pages origin in `docs/site-config.js`.
2. Put the corresponding E.164 number, email, frequency, Privacy URL, and Terms URL in a local `.env`. Never commit `.env`.
3. Confirm the final campaign values in `docs/campaign-submission.md`.
4. Run the complete test suite and the source gate:

   ```powershell
   pytest
   python scripts/verify_campaign.py --env-file .env
   ```

5. Confirm ignored runtime data and credentials are not staged. Commit and push the reviewed source to the public `amcowden97/project-whack-a-mole` repository on `main`.
6. In **Settings → Pages**, choose **Deploy from a branch**, select `main`, select `/docs`, and save. Enable **Enforce HTTPS** when available.
7. Run the live gate:

   ```powershell
   python scripts/verify_campaign.py --env-file .env `
     --live-base-url https://amcowden97.github.io/project-whack-a-mole/
   ```

8. Open all three URLs in a signed-out browser and record the final results below.
9. Capture the live landing page at 1440 × 1200 and visually confirm every CTA item is legible.
10. Copy the final campaign description, message flow, samples, keyword responses, and exact URLs from `campaign-submission.md` into Twilio.

## Final verification record

| Resource | Final URL | HTTP result | Verified UTC |
|---|---|---|---|
| Landing page | `https://amcowden97.github.io/project-whack-a-mole/` | 200 | 2026-08-18 06:48:59Z |
| Privacy Policy | `https://amcowden97.github.io/project-whack-a-mole/privacy.html` | 200 | 2026-08-18 06:48:59Z |
| Terms & Conditions | `https://amcowden97.github.io/project-whack-a-mole/terms.html` | 200 | 2026-08-18 06:48:59Z |
| Public repository | `https://github.com/amcowden97/project-whack-a-mole` | Public | 2026-08-18 06:48:59Z |

- Repository visibility: Public
- Default branch: `main`
- Pages source: `main:/docs`
- Pages build type/status: `legacy` / `built`
- HTTPS enforcement: Enabled
- Screenshot: `campaign-assets/opt-in-page.png` in this verification commit

## Twilio Console actions

- Confirm the registered Brand/business identity is the real legal entity or eligible sole proprietor, not only the product name.
- Associate the approved Campaign with the Messaging Service and its US 10DLC number.
- Submit `START` as the keyword and the full double-opt-in message flow. Keep `YES` as the application's second confirmation step, not a Twilio opt-in keyword.
- Configure HELP and every supported opt-out keyword consistently with the application and Advanced Opt-Out settings.
- Use the exact live Privacy and Terms URLs. Both must stay public, on the same site, and outside authentication.
- Paste representative messages that identify Project Whack-a-Mole, use brackets for variable content, and include the implemented STOP instruction.
- Retest START → YES, HELP, STOP, re-enrollment, scheduled delivery, and signed webhooks from a real handset before resubmission.

The automated gate verifies repository-controlled content and public HTTP behavior. It cannot verify Twilio ownership, Brand approval, Console fields, carrier registration, or that the support mailbox is monitored.
