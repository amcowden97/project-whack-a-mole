# Public website and Twilio submission checklist

Last reviewed: August 17, 2026

## Current status

**Ready for publication verification.** The source pages and SMS implementation are aligned, and the real Twilio number and monitored support email are configured. The public GitHub repository exists; live Pages verification is the remaining publication step.

Planned repository: `https://github.com/amcowden97/project-whack-a-mole`

Planned Pages origin: `https://amcowden97.github.io/project-whack-a-mole/`

| Check | Status | Evidence or remaining action |
|---|---|---|
| Landing CTA content | Ready in source | Project name, START, number location, exact frequency, rates, HELP, STOP, and both policy links are above the fold. |
| Privacy Policy content | Ready in source | Collection, use, mobile-data non-sharing, frequency, rates, HELP, STOP, and contact sections are present. |
| Terms content | Ready in source | Service, frequency, HELP, STOP, carrier disclaimer, rates, liability, and contact sections are present. |
| SMS implementation alignment | Ready in source | Brand, START/YES enrollment, frequency, HELP/STOP, and policy URLs are configuration-backed. Opt-in and HELP messages are capped by tests at 320 characters. |
| Real campaign number | Ready in source | `+18155975338` / `+1 (815) 597-5338` is consistent across the site, environment example, and campaign worksheet. |
| Monitored support contact | Ready in source | `am.cowden.97@gmail.com` is consistent across the site and environment example. |
| Public repository | Ready | `amcowden97/project-whack-a-mole` exists publicly and the authenticated account has administrator access. Source push remains pending. |
| GitHub Pages | Blocked | Publish `main` → `/docs`, then enforce HTTPS. |
| Public URL checks | Blocked | Landing, Privacy, and Terms must each return HTTP 200 without authentication. |
| Live screenshot | Blocked | Capture `campaign-assets/opt-in-page.png` from the deployed URL after all values are final. |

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

Complete this only after deployment.

| Resource | Final URL | HTTP result | Verified UTC |
|---|---|---|---|
| Landing page | Pending | Pending | Pending |
| Privacy Policy | Pending | Pending | Pending |
| Terms & Conditions | Pending | Pending | Pending |
| Public repository | Pending | Pending | Pending |

- Repository visibility: Pending
- Default branch: Pending
- Pages source: Pending
- HTTPS enforcement: Pending
- Screenshot commit: Pending

## Twilio Console actions

- Confirm the registered Brand/business identity is the real legal entity or eligible sole proprietor, not only the product name.
- Associate the approved Campaign with the Messaging Service and its US 10DLC number.
- Submit `START` as the keyword and the full double-opt-in message flow. Keep `YES` as the application's second confirmation step, not a Twilio opt-in keyword.
- Configure HELP and every supported opt-out keyword consistently with the application and Advanced Opt-Out settings.
- Use the exact live Privacy and Terms URLs. Both must stay public, on the same site, and outside authentication.
- Paste representative messages that identify Project Whack-a-Mole, use brackets for variable content, and include the implemented STOP instruction.
- Retest START → YES, HELP, STOP, re-enrollment, scheduled delivery, and signed webhooks from a real handset before resubmission.

The automated gate verifies repository-controlled content and public HTTP behavior. It cannot verify Twilio ownership, Brand approval, Console fields, carrier registration, or that the support mailbox is monitored.
