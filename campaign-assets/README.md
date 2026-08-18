# Campaign evidence

`opt-in-page.png` is a browser-rendered capture of the live enrollment page at 1440 × 1200 pixels for Twilio campaign review. It was captured from `https://amcowden97.github.io/project-whack-a-mole/` on August 18, 2026 UTC and visually verified to show the project name, phone number, START keyword, frequency, rates, HELP, STOP, Privacy link, and Terms link.

```powershell
msedge --headless --disable-gpu --hide-scrollbars --window-size=1440,1200 `
  --screenshot=campaign-assets/opt-in-page.png `
  https://amcowden97.github.io/project-whack-a-mole/
```

For the actual submission, capture the publicly deployed HTTPS page so the evidence exactly matches the URL provided to Twilio. The final acceptance record and required visual checks are in [`docs/PUBLICATION_CHECKLIST.md`](../docs/PUBLICATION_CHECKLIST.md).
