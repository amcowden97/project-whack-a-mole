# Campaign evidence

`opt-in-page.png` is a browser-rendered capture of `docs/index.html` at 1440 × 1200 pixels for Twilio campaign review. Regenerate it after replacing the SMS number/support placeholders or changing enrollment copy:

```powershell
msedge --headless --disable-gpu --hide-scrollbars --window-size=1440,1200 `
  --screenshot=campaign-assets/opt-in-page.png docs/index.html
```

For the actual submission, capture the publicly deployed HTTPS page so the evidence exactly matches the URL provided to Twilio. The final acceptance record and required visual checks are in [`docs/PUBLICATION_CHECKLIST.md`](../docs/PUBLICATION_CHECKLIST.md).
