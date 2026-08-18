window.WHACKAMOLE_SITE = {
  brandName: "Project Whack-a-Mole",
  smsNumber: "+1 (815) 597-5338",
  optInKeyword: "START",
  messageFrequency: "Up to 2 messages/day; frequency varies.",
  supportEmail: "am.cowden.97@gmail.com",
  publicSiteUrl: "https://amcowden97.github.io/project-whack-a-mole/",
  effectiveDate: "August 16, 2026"
};

document.addEventListener("DOMContentLoaded", () => {
  const config = window.WHACKAMOLE_SITE;
  document.querySelectorAll("[data-sms-number]").forEach((node) => { node.textContent = config.smsNumber; });
  document.querySelectorAll("[data-support-email]").forEach((node) => {
    node.textContent = config.supportEmail;
    if (node.tagName === "A") node.href = `mailto:${config.supportEmail}`;
  });
  document.querySelectorAll("[data-effective-date]").forEach((node) => { node.textContent = config.effectiveDate; });
  document.querySelectorAll("[data-message-frequency]").forEach((node) => { node.textContent = config.messageFrequency; });
});
