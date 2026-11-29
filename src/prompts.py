"""Versioned prompt templates.

A prompt is a Markdown file in `prompts/` named after its version (e.g. `generator_doc_v1.md`), with a
`<!-- system -->` part and a `<!-- user -->` part, both Jinja2 templates. A used prompt is never
edited: a change creates a new version file.
"""
from __future__ import annotations

from src import config

SYSTEM_MARK = "<!-- system -->"
USER_MARK = "<!-- user -->"


def load(version: str) -> tuple[str, str]:
    text = config.path("prompts", f"{version}.md").read_text(encoding="utf-8")
    if SYSTEM_MARK not in text or USER_MARK not in text:
        raise ValueError(f"prompt {version} lacks the system/user markers")
    system = text.split(SYSTEM_MARK, 1)[1].split(USER_MARK, 1)[0].strip("\n")
    user = text.split(USER_MARK, 1)[1].strip("\n")
    return system, user


_COMPILED: dict = {}


def compiled(version: str):
    """The compiled system and user templates of a prompt version (compiled once per process)."""
    p = config.path("prompts", f"{version}.md")
    key = (str(p), p.stat().st_mtime_ns)
    if key not in _COMPILED:
        import jinja2  # type: ignore

        system_t, user_t = load(version)
        env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=False)
        _COMPILED[key] = (env.from_string(system_t), env.from_string(user_t))
    return _COMPILED[key]


def render(version: str, **variables) -> tuple[str, str]:
    s, u = compiled(version)
    return s.render(**variables), u.render(**variables)
