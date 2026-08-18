# Twilio A2P 10DLC campaign submission worksheet

Confirm every campaign value and deploy the `docs/` site over public HTTPS before submission.

## Campaign fields

- **Campaign use case:** Low Volume Mixed (informational home-maintenance coaching; no marketing).
- **Campaign description:** Project Whack-a-Mole sends recurring informational home-health summaries, maintenance reminders, evening check-ins, and task confirmations to individuals who explicitly enroll from their own mobile number. Recipients initiate enrollment by texting START and recurring messages begin only after they review the disclosure and reply YES. The campaign contains no third-party marketing or lead generation.
- **Message flow:** End users review the public enrollment instructions at `https://amcowden97.github.io/project-whack-a-mole/`. They voluntarily text START to `+18155975338`. Project Whack-a-Mole replies with the service description, frequency, message/data-rate disclosure, HELP and STOP instructions, Privacy Policy URL, Terms URL, and asks the user to reply YES. Recurring messages remain disabled until YES is received. Consent timestamps, method, disclosure version, and available source metadata are retained. Users opt out in one step by replying STOP or another supported opt-out keyword. Privacy: `https://amcowden97.github.io/project-whack-a-mole/privacy.html`. Terms: `https://amcowden97.github.io/project-whack-a-mole/terms.html`.
- **Opt-in keywords:** `START`
- **Opt-out keywords:** `STOP, STOPALL, UNSUBSCRIBE, CANCEL, END, QUIT, OPTOUT, REVOKE`
- **Help keywords:** `HELP`
- **Embedded links:** Yes (Privacy and Terms links appear in enrollment and HELP messages).
- **Embedded phone number:** No in routine messages. The public call to action displays the campaign number.

## Message samples

1. `Project Whack-a-Mole: Home Health is [84]% — [Comfortable]. Today: [Run dishwasher] ([2] min), [Empty bathroom trash] ([3] min). Projected health: [84]% → [89]%. Reply STOP to unsubscribe.`
2. `Project Whack-a-Mole: Quick evening check-in: did you finish anything around the home? Tell me naturally, or reply “Nothing today.” Reply STOP to unsubscribe.`
3. `Project Whack-a-Mole: Nice! [Kitchen] health is now [94]%. Overall Home Health [84]% → [87]%. Reply STOP to unsubscribe.`

## Keyword messages

- **Opt-in response:** Use the exact rendered value produced by `ComplianceTemplates.opt_in_request()` after configuring the public URLs. Verify it remains at or below Twilio's 320-character campaign-field limit.
- **Confirmation:** `Project Whack-a-Mole: You're enrolled in home-maintenance coaching texts. Up to 2 messages/day; frequency varies. Msg & data rates may apply. Reply HELP for help or STOP to unsubscribe.`
- **Opt-out:** `Project Whack-a-Mole: You have been unsubscribed and will receive no more messages. Reply START to re-enroll.`
- **HELP:** Use the exact rendered value produced by `ComplianceTemplates.help()` after configuring support and policy URLs.

## Submission checklist

- [x] Confirm the SMS number and monitored support email in `site-config.js`.
- [ ] Set the six compliance environment variables documented in the root README to the same public values.
- [ ] Deploy `docs/` and confirm all three pages are publicly accessible without login over HTTPS.
- [ ] Regenerate `campaign-assets/opt-in-page.png` from the deployed or final local page.
- [ ] Confirm the screenshot, message flow, keyword messages, and live site all use identical wording and frequency.
- [ ] Configure the Twilio Messaging Service webhook and Advanced Opt-Out keywords. Do not add YES as a Twilio opt-in keyword; the application uses YES as the second confirmation step.
- [ ] Submit the registered legal brand name—not merely the product name—where Twilio requests business identity.
- [ ] Verify at least two representative samples identify the sender and show the opt-out mechanism.
- [ ] Retain the final disclosure version and deployed policy text used for each consent event.
- [ ] Run `python scripts/verify_campaign.py --env-file .env.example --live-base-url https://amcowden97.github.io/project-whack-a-mole/` and retain the passing output.

This worksheet is operational guidance, not legal advice. Carrier approval is determined by Twilio and The Campaign Registry, and applicable consent/privacy law depends on deployment and recipients.
