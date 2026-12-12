# Launch kit

Copy-paste-ready settings and posts for getting Persona Studio in front of people.
Nothing here is automated. Finish section 0 **before** posting anywhere: the first
thing a visitor sees decides whether they star.

---

## 0. Before you post

In the repo, done:

- [x] Demo GIF at the top of the README (`docs/demo.gif`), recorded from the real app
- [x] Short README, details in `docs/features.md`, neutral sample profiles
- [x] Social card (`docs/social-preview.png`)
- [x] Workflows for the live demo, Docker image, Windows/macOS/Linux apps and PyPI

On GitHub, once each:

- [ ] **Settings → Pages → Source: GitHub Actions**, then run the *Live demo* workflow.
      The README links to https://techqaiser.github.io/persona-studio/.
- [ ] **About** (gear icon): description, website and topics below
- [ ] **Settings → General → Social preview**: upload `docs/social-preview.png`
- [ ] **Settings → General → Features**: turn on Discussions
- [ ] Create the starter issues in section 8

With the next release (0.3.0):

- [ ] On [PyPI](https://pypi.org/manage/account/publishing/) add a pending trusted
      publisher: project `persona-studio`, owner `TechQaiser`, repository
      `persona-studio`, workflow `release.yml`, environment `pypi`. Then add the
      repository variable `PYPI_PUBLISH` = `true`.
- [ ] Set the version in `engine/persona/__init__.py`, `engine/pyproject.toml` and
      `dashboard/package.json`, rename `[Unreleased]` in the CHANGELOG, tag `v0.3.0`
- [ ] Make the new `persona-studio` package public (GitHub → Packages → settings)
- [ ] In the README, shorten the Python line to `pip install "persona-studio[studio]"`
      followed by `persona studio`, and mention the macOS and Linux apps

---

## 1. GitHub repo settings

**Description:**

> Open-source, self-hosted anti-detect browser and profile manager. Coherent
> fingerprints, per-profile proxies and sessions, for people and AI agents.

**Website:** `https://techqaiser.github.io/persona-studio/`

**Topics** (GitHub allows 20):

```
antidetect-browser antidetect anti-detect-browser browser-fingerprinting fingerprint
gologin-alternative multilogin-alternative adspower-alternative stealth-browser
web-scraping browser-automation ai-agents self-hosted privacy playwright camoufox
proxy python react chromium
```

Add `mcp` in place of `chromium` when the MCP server ships.

---

## 2. Show HN

**Title** (HN titles must be plain, no hype — "Show HN:" prefix required):

> Show HN: Persona Studio – browser profiles whose fingerprints agree with themselves

**Body:**

> I built Persona Studio because the commercial anti-detect browsers (Multilogin,
> GoLogin, AdsPower) are $50–100/mo, cloud-only, and closed. It's a self-hosted
> profile manager: each profile gets a *coherent* fingerprint, its own proxy, and
> a persistent session, launched from a web console or CLI.
>
> The part I care about most is coherence. Most fingerprint tools randomise each
> value independently — a macOS user-agent with an NVIDIA GPU, a 4-core phone
> claiming a 1440p screen — and that mismatch is exactly what anti-bot systems
> cross-check. Persona picks a real device archetype first and draws every value
> (OS, UA, GPU, screen, CPU, RAM, timezone, language) from that archetype's pool,
> then shows a live coherence meter and a trust checker that grades the *real*
> browser, not the config.
>
> Stealth backend is pluggable — patched-Chromium (CloakBrowser), patched-Firefox
> (Camoufox), Patchright, or stock Playwright. Python engine + React dashboard,
> MIT licensed. Everything stays on your machine; there's no cloud component.
>
> Honest about the space: anti-detect browsers are dual-use. It's meant for
> QA, ad verification, web automation and privacy research, and the README says
> so: not for ban evasion or fraud.
>
> Live demo: https://techqaiser.github.io/persona-studio/
> Repo: https://github.com/TechQaiser/persona-studio
> Feedback on the coherence approach especially welcome.

**Tips:** Post Tue–Thu, ~8–10am US Eastern. Reply to every comment in the first
2 hours — HN rewards author engagement. Don't ask for upvotes anywhere (fastest
way to get flagged).

---

## 3. Reddit

Read each sub's rules first; some require flair or ban self-promo. Space posts
out over days, don't blast all at once, and reply to comments.

### r/selfhosted (your best fit — loves free replacements for paid SaaS)

**Title:**

> Persona Studio – a self-hosted, open-source alternative to Multilogin/GoLogin (anti-detect browser + profile manager)

**Body:**

> Got tired of the $50–100/mo cloud anti-detect browsers, so I built a self-hosted
> one. Each browser profile looks like a separate real device — coherent
> fingerprint, own proxy, persistent session — managed from a web dashboard or CLI.
> Python + React, MIT, runs entirely on your own box, no telemetry, no cloud.
>
> The thing I think is actually novel: a live *coherence* meter. Instead of
> randomising each fingerprint value, it picks a real device archetype and keeps
> every value consistent, then grades the real launched browser so you can see
> whether it'd actually pass a cross-check.
>
> Live demo (sample data, nothing to install): https://techqaiser.github.io/persona-studio/
>
> Happy to answer setup questions.

### r/privacy

Lead with the privacy/self-hosting angle, less with the multi-accounting angle
(that sub is wary of anything that smells like marketing/growth-hacking). Frame:
"I wanted browser profiles that stay isolated and never phone home to a vendor."

### Others worth a targeted, rules-respecting post

- r/opensource — straight project-launch post
- r/webscraping — the automation/CDP-attach + stealth-engine angle lands here
- r/coolgithubprojects — link + one-liner

---

## 4. Awesome-lists (slow but steady long-tail stars)

Open a PR adding Persona Studio to:

- [awesome-selfhosted](https://github.com/awesome-selfhosted/awesome-selfhosted) —
  under a Browser/Privacy category. Read their strict entry rules (needs license,
  active repo, a one-line description in their exact format).
- [awesome-privacy](https://github.com/pluja/awesome-privacy)
- Any "awesome-web-scraping" / "awesome-playwright" list — the stealth engine fits.

Entry line to reuse:

> - [Persona Studio](https://github.com/TechQaiser/persona-studio) - Self-hosted
>   anti-detect browser & profile manager with coherent fingerprints and per-profile
>   proxies. `MIT` `Python/React`

---

## 5. Product Hunt

Post as a maker. You need: a 240×240 logo, 3–5 gallery images (dashboard,
coherence meter, trust grade, comparison table), the demo GIF, and a first
comment explaining the "why". Launch 12:01am PT; rally a few people to comment
(not just upvote) through the day.

Tagline:

> The open-source, self-hosted anti-detect browser

---

## 6. A technical blog post (dev.to / Hashnode / your site)

Titles that pull in the exact audience searching for this:

- "How I built a *coherent* browser-fingerprint engine (and why randomising each value gets you caught)"
- "Building an open-source alternative to Multilogin in Python + React"

Cross-post to dev.to, Hashnode, and r/programming (if it's genuinely technical,
not a launch ad). Link the repo at the end, not the top.

---

## 7. X / Twitter

Thread, one idea per post, screenshot or GIF on the first:

> 1/ Most anti-detect browsers randomise every fingerprint value independently.
> That's exactly what gets them flagged — anti-bot systems cross-check the values.
>
> 2/ So I built Persona Studio: it picks a real *device archetype* first, then every
> value (OS, GPU, screen, CPU, timezone, language) comes from that one device.
> They all agree.
>
> 3/ Live coherence meter proves it. A trust checker grades the *real* launched
> browser, not the config. [GIF]
>
> 4/ Self-hosted, open source (MIT), free. A local alternative to the $99/mo
> cloud tools. Python engine + React dashboard.
>
> 5/ Repo 👉 https://github.com/TechQaiser/persona-studio

Tag accounts in the web-scraping & automation space; use hashtags sparingly.

---

## 8. Starter issues

Label each `good first issue` and `help wanted`.

1. **Add more locales.** `LOCALES` in `engine/persona/devices.py` has 8. Add one such
   as `ja-JP`, `pt-BR`, `it-IT` or `nl-NL`: its timezone and accept-language list, the
   matching entries in `COUNTRY_TO_LOCALE`, `COUNTRY_GEO` and `LOCALE_TO_COUNTRY`, the
   same locale in `LOCALES` and `COUNTRY_LOCALE` in `dashboard/src/App.jsx`, and a test
   that `generate(locale=...)` passes `validate()`.
2. **Add an Android handset.** The handset list in `engine/persona/devices.py` has six
   models. Add one you own, with its real values (model in the user agent, screen, pixel
   ratio, GPU, cores, memory), and say where each came from.
3. **`persona list --json`.** Other commands have `--json`; `list` doesn't. Add it and a test.
4. **More flags in the proxy column.** `dashboard/src/Flag.jsx` draws ten countries. Add
   yours as a small SVG.
5. **Label the icon buttons for screen readers.** Most icon-only buttons in the
   dashboard have a `title` but no `aria-label`.
6. **Shell completion** for bash, zsh and fish (`persona completion bash`).
7. **Linux and macOS start script**, the equivalent of `start.bat`.

---

## Guardrails

- **Never buy or ask for upvotes/stars.** It gets you banned on HN, PH and Reddit
  and it's obvious in the graph.
- **Keep the "legitimate use" framing** visible everywhere. This space gets
  flagged fast; being upfront that it's for QA, automation and privacy work (and
  not fraud/ban-evasion) is both honest and what keeps posts from getting removed.
- **Respond to everything** in the first few hours of any launch. Engagement, not
  the post itself, is what ranks.
