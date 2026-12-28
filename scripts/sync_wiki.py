"""Sync a documentation directory to a flat GitHub Wiki with a generated sidebar."""

from __future__ import annotations

import argparse
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

SPECIAL_TOP_LEVEL_PAGES = frozenset({"Home.md", "_Footer.md", "_Header.md"})
IGNORED_TOP_LEVEL_PAGES = frozenset({"_Sidebar.md"})
RESERVED_SLUGS = frozenset({"home", "_footer", "_header", "_sidebar"})
DATE_PREFIX_PATTERN = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")
TOKEN_SPLIT_PATTERN = re.compile(r"[-_]+")


@dataclass(frozen=True)
class WikiPage:
    label: str
    slug: str


@dataclass
class FolderNode:
    name: str
    label: str
    pages: list[WikiPage] = field(default_factory=list)
    children: dict[str, FolderNode] = field(default_factory=dict)


def split_tokens(name: str) -> list[str]:
    return [token for token in TOKEN_SPLIT_PATTERN.split(name) if token]


def title_case_token(token: str) -> str:
    if any(ch.isupper() for ch in token):
        return token
    return token.capitalize()


def title_case_phrase(name: str) -> str:
    return " ".join(title_case_token(token) for token in split_tokens(name))


def build_slug(relative_md_path: Path) -> str:
    tokens: list[str] = []
    for part in relative_md_path.parent.parts:
        tokens.extend(title_case_token(token) for token in split_tokens(part))
    tokens.extend(
        title_case_token(token) for token in split_tokens(relative_md_path.stem)
    )
    return "-".join(tokens)


def build_page_label(stem: str) -> str:
    match = DATE_PREFIX_PATTERN.match(stem)
    if match:
        date_str, rest = match.groups()
        return f"{title_case_phrase(rest)} ({date_str})"
    return title_case_phrase(stem)


def is_hidden(relative_path: Path) -> bool:
    return any(part.startswith(".") for part in relative_path.parts)


def clear_wiki_dir(wiki_dir: Path) -> None:
    wiki_dir.mkdir(parents=True, exist_ok=True)
    for entry in wiki_dir.iterdir():
        if entry.name == ".git":
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()


def render_folder(node: FolderNode, indent: int, lines: list[str]) -> None:
    prefix = "  " * indent
    for page in sorted(node.pages, key=lambda p: (p.label.lower(), p.slug.lower())):
        lines.append(f"{prefix}- [{page.label}]({page.slug})")
    for child_name in sorted(node.children, key=str.lower):
        child = node.children[child_name]
        lines.append(f"{prefix}- **{child.label}**")
        render_folder(child, indent + 1, lines)


def render_sidebar(
    has_home: bool,
    top_level_pages: list[WikiPage],
    root_folders: dict[str, FolderNode],
    repo_url: str | None,
) -> str:
    lines: list[str] = []
    if has_home:
        lines.append("- [Home](Home)")
    for page in sorted(
        top_level_pages,
        key=lambda p: (p.label.lower(), p.slug.lower()),
    ):
        lines.append(f"- [{page.label}]({page.slug})")

    for folder_name in sorted(root_folders, key=str.lower):
        folder = root_folders[folder_name]
        if lines:
            lines.append("")
        lines.append(f"### {folder.label}")
        render_folder(folder, 0, lines)

    if repo_url:
        if lines:
            lines.append("")
        lines.append("---")
        lines.append(f"- [Repository]({repo_url})")

    return "\n".join(lines) + "\n"


def get_or_create_folder(
    root_folders: dict[str, FolderNode],
    parts: tuple[str, ...],
) -> FolderNode:
    current_map = root_folders
    node: FolderNode | None = None
    for part in parts:
        node = current_map.get(part)
        if node is None:
            node = FolderNode(name=part, label=title_case_phrase(part))
            current_map[part] = node
        current_map = node.children
    if node is None:
        raise ValueError("Folder path must not be empty.")
    return node


def sync_wiki(
    source_dir: Path,
    wiki_dir: Path,
    repo_url: str | None = None,
) -> None:
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Source directory does not exist: {source_dir}")

    clear_wiki_dir(wiki_dir)

    seen_slugs: dict[str, Path] = {}
    has_home = False
    top_level_pages: list[WikiPage] = []
    root_folders: dict[str, FolderNode] = {}

    source_files = sorted(
        (path for path in source_dir.rglob("*") if path.is_file()),
        key=lambda path: path.relative_to(source_dir).as_posix().lower(),
    )

    for src_path in source_files:
        rel_path = src_path.relative_to(source_dir)
        if is_hidden(rel_path):
            continue

        is_top_level = len(rel_path.parts) == 1
        if is_top_level and rel_path.name in IGNORED_TOP_LEVEL_PAGES:
            continue

        if is_top_level and rel_path.name in SPECIAL_TOP_LEVEL_PAGES:
            shutil.copy2(src_path, wiki_dir / rel_path.name)
            if rel_path.name == "Home.md":
                has_home = True
            continue

        if rel_path.suffix != ".md":
            dest_path = wiki_dir / rel_path
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dest_path)
            continue

        slug = build_slug(rel_path)
        slug_key = slug.lower()
        if slug_key in RESERVED_SLUGS:
            raise ValueError(
                f"Wiki slug '{slug}' from '{rel_path.as_posix()}' "
                "conflicts with a reserved wiki page name."
            )
        if slug_key in seen_slugs:
            raise ValueError(
                f"Wiki slug collision on '{slug}': "
                f"'{seen_slugs[slug_key].as_posix()}' and '{rel_path.as_posix()}'."
            )
        seen_slugs[slug_key] = rel_path

        shutil.copy2(src_path, wiki_dir / f"{slug}.md")
        page = WikiPage(label=build_page_label(rel_path.stem), slug=slug)
        if is_top_level:
            top_level_pages.append(page)
        else:
            folder_node = get_or_create_folder(root_folders, rel_path.parent.parts)
            folder_node.pages.append(page)

    sidebar_content = render_sidebar(has_home, top_level_pages, root_folders, repo_url)
    (wiki_dir / "_Sidebar.md").write_text(sidebar_content, encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Flatten docs into a GitHub Wiki directory and build _Sidebar.md."
    )
    parser.add_argument("source_dir", type=Path, help="Source docs directory.")
    parser.add_argument("wiki_dir", type=Path, help="Target cloned wiki directory.")
    parser.add_argument(
        "--repo-url",
        default=None,
        help="Optional repository URL appended to the generated sidebar.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    sync_wiki(args.source_dir, args.wiki_dir, repo_url=args.repo_url)


if __name__ == "__main__":
    main()
