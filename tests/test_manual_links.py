"""The manual must not point at pages that do not exist, and must never contain a real-looking GitHub token."""
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
LINK = re.compile(r"\]\(([^)#\s]+\.md)(?:#[^)]*)?\)")
TOKEN = re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|github_pat_[A-Za-z0-9_]{20,}")


def test_every_relative_markdown_link_resolves():
    bad = []
    for page in DOCS.glob("*.md"):
        for target in LINK.findall(page.read_text(encoding="utf-8")):
            if not target.startswith("http") and not (page.parent / target).exists():
                bad.append(f"{page.name} -> {target}")
    assert not bad, bad


def test_the_server_installation_chapter_is_in_the_index_and_has_no_token():
    index = (DOCS / "README.md").read_text(encoding="utf-8")
    chapter = (DOCS / "server-installation.md").read_text(encoding="utf-8")
    assert "server-installation.md" in index
    assert not TOKEN.search(chapter) and not TOKEN.search(index)
    for part in ("Part 3. With a token or without", "Fresh installation", "Upgrade in place", "Forced reinstall", "Going back"):
        assert part in chapter
