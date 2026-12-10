# AI Automation Radar & Free n8n Templates

Daily open-source intelligence radar for AI Agents, MCP tools, and n8n workflows — plus 3 ready-to-import free n8n workflow templates powered by lightweight Pay-Per-Event Apify Actors.

- Live Radar & RSS Feed: https://ZhangPerry.github.io/ai-automation-radar/
- Free n8n Templates: [`templates/`](./templates/)
- Apify PPE Actors: https://github.com/ZhangPerry/apify-ai-actors
- Apify Developer Profile: https://apify.com/huanxi12301

## Included Free n8n Workflows
1. `01-daily-ai-intel-digest.json` — Eliminates `@apify/n8n-nodes-apify` 300s sync timeouts and LLM token bloat (`fastMode: true`, `maxCharsPerItem: 6000`).
2. `02-daily-github-competitor-radar.json` — Tracks competitor GitHub release velocity and open-issue pain points via official REST APIs.
3. `03-daily-llms-txt-rag-sync.json` — Bundles `/llms.txt`, `/llms-full.txt`, and `sitemap.xml` docs into token-budgeted Markdown chunks for RAG/MCP pipelines.

## Compliance
Only aggregates public APIs, RSS/Atom feeds, and open-source metadata. Zero PII scraping, zero paywall bypassing.
