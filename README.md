# ChunkyTortoise Portfolio

Personal portfolio site for Cayman Roden (AI Engineer), built with Tailwind CSS and deployed via GitHub Pages.

**Live site**: [chunkytortoise.github.io](https://chunkytortoise.github.io)

## What this site demonstrates

- **Working CI** - the [cmux interop demo](demos/cmux-interop/) ships 8 fail-closed controls exercised by [GitHub Actions](.github/workflows/cmux-interop-demo.yml) on every change to the demo
- **Technical writing** - [blog posts](https://chunkytortoise.github.io/blog.html) on contract testing with pact-python v3, handoffs between bots, and retrieval

## Repo layout

| Path | Contents |
|---|---|
| `index.html`, `about.html`, `projects.html`, `blog.html` | Core landing pages (search-indexed) |
| `blog/` | Long-form writeups |
| `demos/cmux-interop/` | Runnable Python demo with its own test suite and CI workflow |
| `resume/` | Linked resume PDF |
| `attack-replay/` | Built static copy of the replay site from [mcp-agent-attack-harness](https://github.com/ChunkyTortoise/mcp-agent-attack-harness). Do not edit by hand: run `BASE_PATH=/attack-replay SITE_URL=https://chunkytortoise.github.io/attack-replay pnpm --dir web build` there, then replace this folder with `web/out`. `.nojekyll` keeps GitHub Pages from dropping its `_next/` folder |
| `SPONSORS.html`, `demos/cmux-interop/index.html`, `assets/css/style.css` | Saved copies of what GitHub Pages used to build from Markdown. `.nojekyll` turns that build off, so editing `SPONSORS.md` or the demo's `README.md` does not update them |
| most other top-level pages | Retired routes, stubbed with noindex redirects to the homepage |

## Local development

```bash
npm install          # installs tailwindcss (dev dependency)
npm run build:css    # rebuilds tw.css from tw-input.css
```

The cmux interop demo tests run independently:

```bash
cd demos/cmux-interop && make test   # 8 controls, python3 unittest
```

CI: [![cmux interop safety fixtures](https://github.com/ChunkyTortoise/chunkytortoise.github.io/actions/workflows/cmux-interop-demo.yml/badge.svg)](https://github.com/ChunkyTortoise/chunkytortoise.github.io/actions/workflows/cmux-interop-demo.yml)
