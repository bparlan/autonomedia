"""Find a just-published post on the account's own page, by its opening words.

Sites mark posts up differently and change often, so this does not rely on a
post container class. It finds the *smallest* element whose text holds the
post's opening words, then walks up from it to the nearest link that matches
the platform's post-link pattern. Starting from the text (not from a link)
keeps a neighbouring post's link from being credited to this one.
"""

from __future__ import annotations

import re
from typing import Any

FIND_LINK_JS = r"""([needle, source]) => {
  const rx = new RegExp(source);
  const norm = (s) => (s || '').replace(/\s+/g, ' ');
  const holders = [...document.querySelectorAll('div,span,p,article,li')]
    .filter((e) => norm(e.innerText).includes(needle));
  const deepest = holders.filter(
    (e) => ![...e.children].some((c) => norm(c.innerText).includes(needle)),
  );
  for (const start of deepest) {
    let node = start;
    for (let depth = 0; depth < 16 && node; depth += 1, node = node.parentElement) {
      const hit = [...node.querySelectorAll('a[href]')]
        .map((a) => a.getAttribute('href'))
        .find((href) => rx.test(href));
      if (hit) return hit;
    }
  }
  return null;
}"""


def opening_words(body: str, length: int = 60) -> str:
    """The post's first words, before any link (sites shorten displayed URLs)."""
    return " ".join(body.split("http", 1)[0].split())[:length].strip()


async def find_post_link(
    page: Any,
    url: str,
    body: str,
    link_pattern: str,
    *,
    attempts: int = 6,
    wait_ms: int = 2_500,
    settle_ms: int = 2_500,
) -> str | None:
    """Open ``url`` and return the href of the post that starts like ``body``."""
    needle = opening_words(body)
    if not needle:
        return None
    for attempt in range(attempts):
        if attempt:
            await page.wait_for_timeout(wait_ms)
        try:
            await page.goto(url)
        except Exception:  # noqa: BLE001 - a slow load: try again
            continue
        await page.wait_for_timeout(settle_ms)
        try:
            href = await page.evaluate(FIND_LINK_JS, [needle, link_pattern])
        except Exception:  # noqa: BLE001 - mid-navigation: try again
            continue
        if href:
            return str(href)
    return None


def absolute(base: str, href: str) -> str:
    if re.match(r"^https?://", href):
        return href
    return base.rstrip("/") + "/" + href.lstrip("/")
