<div align="center">

# Persona Studio

**Anti-bots don't read one value. They cross-check them all.**<br>
Persona Studio gives every browser profile an identity whose parts agree, then grades the real browser to prove it.

The open-source, self-hosted anti-detect browser and profile manager, for people and AI agents.

[![CI](https://github.com/TechQaiser/persona-studio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/TechQaiser/persona-studio/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/TechQaiser/persona-studio)](https://github.com/TechQaiser/persona-studio/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/TechQaiser/persona-studio/total)](https://github.com/TechQaiser/persona-studio/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[**Live demo**](https://techqaiser.github.io/persona-studio/) · [Install](#install) · [Features](docs/features.md) · [CLI](engine/README.md) · [Changelog](CHANGELOG.md)

![Creating a profile, fixing a mismatch, grading the real browser and launching it](docs/demo.gif)

</div>

## Why Persona Studio

- **Coherent.** It picks a real device first, then takes every value from it: OS,
  GPU, screen, CPU, RAM, timezone, language. Randomising each one separately is
  how a "macOS" browser ends up with an NVIDIA GPU.
- **Verified.** The trust check opens the browser and grades what a site would
  see, not what the settings say. When something doesn't match, it says what.
- **Yours.** No account, no cloud, no telemetry. Profiles, cookies and proxy
  passwords stay on your machine.

## Install

**Windows app.** Download the zip from the
[latest release](https://github.com/TechQaiser/persona-studio/releases/latest),
unzip it and run `PersonaStudio.exe`.

**Docker** (Linux, macOS, Windows):

```bash
git clone https://github.com/TechQaiser/persona-studio.git && cd persona-studio && docker compose up
```

Dashboard on http://localhost:8787. The browsers it launches appear at
http://localhost:6080/vnc.html; the log prints the password.

**Python library and CLI** (3.9+):

```bash
pip install "persona-studio[studio] @ git+https://github.com/TechQaiser/persona-studio#subdirectory=engine"
playwright install chromium
persona create qa-london --os windows --locale en-GB --engine playwright && persona launch qa-london
```

To run the dashboard from source, see [CONTRIBUTING.md](CONTRIBUTING.md#setup).

## Use it from code

```python
from persona import Profile, ProfileStore, generate
from persona.drivers import session

store = ProfileStore()
agent = store.save(Profile(name="agent-01", fingerprint=generate(os="windows", locale="en-GB")))

with session(agent, store) as browser:          # a Playwright browser context
    page = browser.new_page()
    page.goto("https://example.com")
```

Already have a Playwright, Puppeteer or Selenium script? `persona attach agent-01`
opens the profile and prints the CDP address to connect to.

## Compared with the commercial tools

|  | **Persona Studio** | Multilogin | GoLogin | AdsPower |
|---|:---:|:---:|:---:|:---:|
| **Price** | **Free** | from ~$99/mo | from ~$49/mo | free tier + paid |
| **Open source** | ✅ MIT | ❌ | ❌ | ❌ |
| **Self-hosted — data never leaves your machine** | ✅ | ❌ cloud | ❌ cloud | ❌ cloud |
| **Live coherence meter** (proves the fingerprint agrees with itself) | ✅ | ❌ | ❌ | ❌ |
| **Trust checker** — grades the *real* browser, not the config | ✅ | ❌ | ❌ | ❌ |
| **Patched-binary stealth engine** | ✅ Cloak / Camoufox | ✅ | ⚠️ | ✅ |
| **Proxy pool + leak/DNS/TLS tests** | ✅ | partial | partial | partial |
| **CLI + Python API** | ✅ | ❌ | limited | limited |
| **Cloud team sync** | ❌ *(local-first by design)* | ✅ | ✅ | ✅ |

<sub>Pricing and feature comparison are approximate and based on each vendor's public plans at the time of writing — check their sites for current details. There is no hosted team sync on purpose: your sessions stay on your machine.</sub>

## What's in it

| | |
|---|---|
| **Identity** | Coherent desktop and Android fingerprints, pinned per profile, with a live coherence meter |
| **Checks** | Trust grade from the real browser, TLS/JA3, WebRTC leaks, which DNS resolvers were seen, one-click auto-adjust |
| **Proxies** | HTTP, SOCKS4/5 with passwords, pool with health checks, timezone and location from the exit IP |
| **Sessions** | Persistent and isolated, cookie import/export, history with rollback, backup, scheduled warm-up |
| **Scale** | Bulk create and edit, CSV round-trip, import from GoLogin, AdsPower and Multilogin |
| **Automation** | CDP attach, local HTTP API, CLI, Python API |
| **Security** | Loopback-only API with a per-start token, encrypted proxy passwords |
| **Engines** | Swap the browser per profile: CloakBrowser, Camoufox, Patchright or Playwright |

Every feature in detail: [docs/features.md](docs/features.md).

## Known limits

- No tool is undetectable. The built-in Playwright engine passes basic bot tests;
  for stricter sites use CloakBrowser or Camoufox with a good proxy.
- A profile whose OS differs from your machine still has your machine's fonts on
  Playwright and Patchright. Persona warns before it launches one.
- Camoufox presents its own Firefox fingerprint, not the one shown in the editor.

The full list is in [What happens at launch](docs/features.md#what-happens-at-launch).

## Roadmap

Next: an MCP server so AI agents can create and drive profiles, then a desktop
window instead of a browser tab. Have a need that isn't covered?
[Open an issue](https://github.com/TechQaiser/persona-studio/issues/new/choose).

Contributions are welcome, and new device archetypes are the easiest place to
start: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Legitimate use & responsibility

Persona Studio is for QA and ad-verification testing, web automation, privacy
research, and managing accounts you are allowed to run.

Do **not** use it for fraud, credential stuffing, spam, evading bans you've
earned, or anything that violates a site's terms of service or the law. You are
responsible for how you use it.

## License

[MIT](LICENSE)
