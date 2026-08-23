"""Agent tool: web search and fetch.

Registered as tools: web_search, web_fetch.
Uses DuckDuckGo Instant Answer API for search and requests for fetch.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote


class ToolWebComponent:
    inject = ["tools"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        fetch_timeout = cfg.get("fetch_timeout", 15)

        def web_search(query: str, **kwargs: Any) -> dict[str, Any]:
            """Search the web for information. Returns relevant results with titles and URLs."""
            try:
                import requests
                url = f"https://api.duckduckgo.com/?q={quote(query)}&format=json&no_html=1&skip_disambig=1"
                resp = requests.get(url, timeout=10, headers={"User-Agent": "knot-harness/1.0"})
                resp.raise_for_status()
                data = resp.json()

                results: list[dict[str, str]] = []
                abstract = data.get("AbstractText", "")
                if abstract:
                    results.append({
                        "title": data.get("Heading", query),
                        "url": data.get("AbstractURL", ""),
                        "snippet": abstract,
                    })

                for topic in data.get("RelatedTopics", [])[:5]:
                    if isinstance(topic, dict) and "Text" in topic:
                        results.append({
                            "title": topic.get("FirstURL", "").rsplit("/", 1)[-1].replace("_", " "),
                            "url": topic.get("FirstURL", ""),
                            "snippet": topic.get("Text", ""),
                        })

                return {"query": query, "results": results, "count": len(results)}
            except Exception as exc:
                return {"query": query, "results": [], "error": str(exc)}

        def web_fetch(url: str, **kwargs: Any) -> dict[str, Any]:
            """Fetch content from a URL. Returns the page content as text."""
            try:
                import requests
                resp = requests.get(
                    url,
                    timeout=fetch_timeout,
                    headers={"User-Agent": "knot-harness/1.0"},
                    allow_redirects=True,
                )
                resp.raise_for_status()
                content_type = resp.headers.get("Content-Type", "")
                max_chars = 50000 if "text/html" in content_type else 10000
                return {
                    "url": url,
                    "status": resp.status_code,
                    "content": resp.text[:max_chars],
                    "content_type": content_type,
                }
            except Exception as exc:
                return {"url": url, "content": "", "error": str(exc)}

        disposers = [
            ctx.tools.register("web_search", web_search),
            ctx.tools.register("web_fetch", web_fetch),
        ]

        def dispose() -> None:
            for d in disposers:
                d()

        return dispose


component = ToolWebComponent()