# Features

Everything Persona Studio does, in detail. For a quick look, start with the
[README](../README.md); for commands, see the [CLI reference](../engine/README.md).

- [Identity](#identity) · [Checks](#checks) · [Proxies](#proxies) · [Sessions](#sessions)
- [Profiles at scale](#profiles-at-scale) · [Automation](#automation) · [Security](#security) · [Dashboard](#dashboard)
- [How it works](#how-it-works) · [Engines](#manager--pluggable-engines) · [What happens at launch](#what-happens-at-launch)

## Identity

| | |
|---|---|
| **Coherent fingerprints** | OS, user agent, GPU, screen, CPU, RAM, timezone and language are drawn from one real device, so they agree |
| **Live coherence meter** | Re-scores the identity on every edit and names the value that doesn't fit |
| **Same device every launch** | Each profile's identity is pinned, so a logged-in account never sees its device change |
| **Phones too** | Android profiles with the real handset model, GPU, screen, touch and pixel ratio |
| **Full control** | Canvas, WebRTC, audio, fonts, geolocation, media devices, Do Not Track, extra launch flags |
| **Collision detector** | Finds two profiles that share a fingerprint before a site links them (`persona collisions`) |

## Checks

| | |
|---|---|
| **Trust check** | Opens the real browser and grades what a fingerprinting script would see (`persona trust`) |
| **Auto-adjust** | Rewrites mismatched values to what the browser actually presents (`persona align`) |
| **TLS / JA3** | Reads the handshake, the layer JavaScript can't reach (`persona tls`) |
| **DNS resolver test** | Shows which resolvers a test service saw, and whether they match the proxy's country. It doesn't prove the route (`persona dns`) |
| **Health page** | Coherence, proxy, trust grade and schedule for every profile on one page |

## Proxies

| | |
|---|---|
| **HTTP, HTTPS, SOCKS4 and SOCKS5** | SOCKS5 with a username and password works through a local bridge, which Chromium can't do itself |
| **Paste any format** | `host:port:user:pass`, `user:pass@host:port`, `socks5://...` |
| **Pool** | Import a list, health-check it, assign it round-robin across profiles |
| **Follows the exit IP** | Timezone, geolocation and (optionally) languages come from where the proxy really exits |
| **DNS lockdown** | Nothing is resolved by your own DNS while a proxy is set |
| **Traffic saver** | Block images and make video click-to-play, per profile, for proxies billed per GB |
| **Change IP** | One click calls the rotation URL of a rotating proxy |

## Sessions

| | |
|---|---|
| **Persistent** | Cookies and site storage survive between launches, isolated per profile |
| **Cookie import/export** | Cookie-Editor JSON, Playwright storage state, Netscape `cookies.txt` |
| **History** | A snapshot after each session; roll a profile back from the editor |
| **Backup and restore** | The profile and its whole session in one portable file |
| **Warm-up** | Human-paced browsing on a schedule, so a new profile has ordinary history |
| **Keep or clear** | Choose per profile what stays on close: storage, history, passwords, tabs, extensions |

## Profiles at scale

| | |
|---|---|
| **Bulk create** | Hundreds or thousands of coherent profiles across OS and country, with name templates such as `{word}-{US\|UK}-{n}` |
| **CSV round-trip** | Export, edit in a spreadsheet, import with a preview of the changes |
| **Bulk edit** | One change applied to a whole selection, coherently |
| **Import** | From GoLogin, AdsPower and Multilogin exports |
| **Organise** | Folders, tags, search, filters |

## Automation

| | |
|---|---|
| **Attach over CDP** | Drive a live profile from Playwright, Puppeteer or Selenium (`persona attach`) |
| **HTTP API** | Everything the dashboard does, on localhost ([reference](../engine/README.md#http-api)) |
| **Python API and CLI** | Generate, validate, store and launch profiles from code or a terminal |

## Security

| | |
|---|---|
| **Local only** | No account, no telemetry, no cloud component |
| **Guarded API** | Loopback only, per-start token, origin and `Host` checks ([details](#local-api-security)) |
| **Encrypted vault** | Proxy passwords encrypted at rest behind a master password (`persona vault`) |
| **One profile, one browser** | A session lock stops a profile from being opened twice |

## Dashboard

Profile grid, editor, health, engines, proxies, folders, automation and settings;
light and dark themes; a command palette (Ctrl/⌘ K). Browser downloads show their
progress.

## How it works

```
             ┌──────────────┐
   pick OS → │  archetype   │   curated real-world combos (engine/persona/devices.py)
             └──────┬───────┘
                    │  every value drawn from this archetype's pool
                    ▼
             ┌──────────────┐        ┌──────────────┐
             │ Fingerprint  │───────▶│  validate()  │   coherence gate
             └──────┬───────┘        └──────────────┘
                    │
        ┌───────────┴────────────┐
        ▼                        ▼
  context options          stealth.js init script
  (UA, viewport, locale,   (navigator.platform, WebGL,
   timezone, proxy, CH)     hardwareConcurrency, webdriver, canvas noise)
        └───────────┬────────────┘
                    ▼
          Chromium (persistent context per profile)
```

See [architecture.md](architecture.md) for the full walkthrough.

## Manager + pluggable engines

Persona's job is to be the **manager** — coherent identities, proxies, sessions,
folders, and a dashboard. The actual stealth browser is a **pluggable engine** you
choose per profile:

| Engine | Strength | Notes |
|---|---|---|
| `cloak` ⭐ | Patched Chromium binary | **Recommended.** CloakBrowser — C++-level fingerprint/TLS/CDP patches; reaches Cloudflare/DataDome/reCAPTCHA-v3-grade evasion. |
| `camoufox` ⭐ | Patched Firefox (C++-level) | **Recommended.** Among the strongest open options; brings its own coherent fingerprint, pinned per profile by Persona. |
| `patchright` | Runtime-patched Playwright | Drop-in; fixes `webdriver`/CDP leaks the stock engine can't. |
| `playwright` | Built-in, always available | Stock Chromium + injected stealth script. Passes basic bot tests (BrowserScan, sannysoft); can't beat TLS/CDP-level detection. |

```bash
persona engines                          # see what's installed + which is default
persona create acct-01 --engine cloak    # pick a backend per profile
persona default-engine cloak             # set the default for new profiles
```

CloakBrowser is the default out of the box. The last engine you choose anywhere
becomes the default for the next profile you create.

Being honest about limits: pure JavaScript injection (the `playwright` engine)
has a ceiling — for Cloudflare / DataDome / reCAPTCHA-v3-grade evasion, pair a
runtime-patched engine with a residential proxy and a warmed-up session. Persona
stays the same manager over all of them.

## What happens at launch

A coherent fingerprint on paper isn't enough. What matters is what the site
*actually sees* when the browser opens. Every launch applies these, and each
one was checked against a real browser, not only in unit tests:

| Protection | What it fixes |
|---|---|
| **Pinned identity** | Camoufox would otherwise generate a new device on every launch, and Cloak picks its own seed. Each profile's engine fingerprint is created once and kept in its user-data dir (`.persona-camoufox-fingerprint.json`, `.cloakbrowser-seed`). A backup/restore keeps the device; "duplicate as template" gets a new one. |
| **Persona's values reach Cloak** | Cores, RAM, screen, GPU vendor/renderer and platform are passed as `--fingerprint-*` flags, so the Coherence meter grades what the site sees. |
| **Real Chrome version** | The UA moves to the engine's real Chromium major (it differs per engine and release), and the dashboard follows. A UA older than the engine gets caught by feature detection. |
| **`userAgentData` + Client Hints** | On Playwright/Patchright the full UA metadata is set through CDP, so `navigator.userAgentData`, `sec-ch-ua*` headers and the UA all agree. Without it, `HeadlessChrome` would show through. |
| **`devicePixelRatio`** | Part of the device: Macs are 2, phones use their panel's exact ratio, Windows 1536x864 is 1.25. A Mac at 1 is an instant tell. |
| **`deviceMemory`** | Reported the way Chrome does it (a power of two, max 8). A raw "16" is a value no real Chrome produces. |
| **Exit-IP timezone + geolocation** | The proxy's exit IP is looked up *through the proxy*, and the browser uses that IP's timezone and city. Each profile gets its own nearby spot, stable across launches, instead of every profile sharing one capital-city point. If the lookup fails, the stored values are used. |
| **DNS lockdown** | `--host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE <proxy>, EXCLUDE localhost"`: blocks local lookups except for the proxy host and localhost. `persona dns` reports resolver observations, not routing proof. |
| **WebRTC** | Real IP never exposed. On Cloak the ICE candidate is rewritten to the proxy's exit IP. |
| **SOCKS5 with auth** | A loopback bridge holds the credentials and passes hostnames to the proxy unresolved. The proxy pool's health check uses it too. |
| **Engine/machine warnings** | No JS patch can change the fonts your machine really has. A profile whose OS differs from this machine on Playwright/Patchright, a Linux/Android profile on Cloak, or a macOS profile on Cloak off a Mac gets a warning at `persona launch` and on the Health page. |
| **Extra launch flags** | Per profile (dashboard → editor → *Extra launch flags*). Flags Persona manages itself (proxy, user-data dir, DNS lockdown, debugging port, extensions, Cloak seed) are ignored with a warning instead of silently undoing a protection. |

**Engine coverage**

| | `cloak` | `camoufox` | `patchright` / `playwright` |
|---|:---:|:---:|:---:|
| Pinned identity across launches | ✅ | ✅ | ✅ (seeded stealth script) |
| Persona's hardware/GPU/screen presented | ✅ | its own (Firefox) | ✅ |
| Chrome version synced to engine | ✅ | n/a (Firefox) | ✅ |
| Exit-IP timezone + geolocation | ✅ | ✅ (its own geoip) | ✅ |
| DNS lockdown | ✅ | Firefox proxies DNS | ✅ |
| Authenticated SOCKS5 | ✅ via bridge | ✅ via bridge | ✅ via bridge |
| Real-OS font rendering | Windows/macOS personas | ✅ | ❌ host fonts (warned) |

**Known limits**

- Cloak in a visible window takes `devicePixelRatio` from the real screen, so a
  macOS profile needs a HiDPI display (and the Mac fonts installed). The trust
  check flags a mismatch; headless launches are emulated correctly.
- Camoufox profiles still show a Chrome-style fingerprint in the dashboard,
  while the site sees Camoufox's own pinned Firefox fingerprint.
- Camoufox's canvas changes per session. Firefox's built-in fingerprinting
  protection does that for every real Firefox user, so Persona leaves it as is.
- The exit-IP lookup calls a public echo service (ipwho.is / ipapi.co)
  *through the proxy*. Your real IP isn't exposed, but launch takes about a
  second longer.

## Local API security

`persona serve` listens on `127.0.0.1` only. Any web page open in your browser
can reach localhost, so the API also requires a per-start token, which the
dashboard picks up automatically. CORS only allows the dashboard's own origin,
and requests with a non-loopback `Host` header are refused (this blocks DNS
rebinding). Scripts read the token from `~/.persona/api-token`. See
[engine/README.md](../engine/README.md#http-api) for details and the environment
variables to extend it.
