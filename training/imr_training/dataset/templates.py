"""Template-built prompts for thin types (docs/SPEC.md, Step 1, "Sources").

Only used to fill a type that real sources cannot fill, at most 30% of it, marked `synthetic: true`.
Built from hand-written parts (task x framework x constraint), never by a language model.
The task lists are written per level, so the level hint comes from what is being asked.
"""

from __future__ import annotations

import itertools
import random
from collections.abc import Collection

from .dedupe import exact_key
from .record import Record

SOURCE = "imr-templates"
LICENCE = "MIT (written for this project)"

FRONTEND_FRAMEWORKS = ["React", "Vue", "Svelte", "Angular", "plain HTML and CSS", "Next.js", "Tailwind CSS"]

FRONTEND_TASKS: dict[str, list[str]] = {
    "L1": [
        "How do I change the colour of a button when I hover over it in {fw}?",
        "How do I make a link open in a new tab in {fw}?",
        "How do I put two buttons next to each other in {fw}?",
        "Make the heading on my page bigger and bold using {fw}.",
        "How do I add a background image to a section in {fw}?",
        "How can I round the corners of a card in {fw}?",
        "How do I hide an element on small screens with {fw}?",
        "How do I add a simple footer with copyright text in {fw}?",
    ],
    "L2": [
        "Build a {component} in {fw}{constraint}.",
        "Write a {component} component using {fw}{constraint}.",
        "Create a {component} with {fw}{constraint}.",
        "I need a {component} in {fw}{constraint}. Can you write it?",
    ],
    "L3": [
        "Build a {component3} in {fw}{constraint}.",
        "Implement a {component3} using {fw}{constraint}.",
        "Write a production-ready {component3} in {fw}{constraint}.",
        "My {component3} in {fw} re-renders too often and feels sluggish. "
        "How should I restructure it{constraint}?",
    ],
    "L4": [
        "Design the state management and component structure for a {app} in {fw}{constraint}.",
        "Build a {component4} in {fw}{constraint}, and explain the trade-offs you made.",
        "Plan the migration of a large {app} from class components to a modern {fw} setup{constraint}.",
        "Set up a design system for a {app} in {fw}: tokens, theming and shared components{constraint}.",
    ],
    "L5": [
        "Design a rendering strategy for a {app5} in {fw} that stays at 60 fps with {scale}{constraint}.",
        "Build a {component5} in {fw} from scratch{constraint}, without using an existing library for it.",
        "Architect the frontend of a {app5} in {fw} so that it copes with {scale}{constraint}. "
        "Cover rendering, data flow and testing.",
    ],
}

FRONTEND_SLOTS: dict[str, list[str]] = {
    "component": [
        "dropdown menu",
        "modal dialog",
        "tabs component",
        "login form",
        "image carousel",
        "navigation bar",
        "accordion",
        "toast notification",
        "pagination control",
        "search box with suggestions",
        "pricing table",
        "star rating input",
        "progress bar",
        "dark mode toggle",
    ],
    "component3": [
        "sortable, filterable data table",
        "multi-step checkout form with validation",
        "date range picker",
        "drag-and-drop file uploader with progress",
        "infinite-scroll feed",
        "autocomplete input that calls an API with debouncing",
        "responsive dashboard layout with a collapsible sidebar",
        "form builder with dynamic fields",
    ],
    "component4": [
        "virtualised table that handles 100,000 rows",
        "rich text editor with mentions and slash commands",
        "kanban board with drag-and-drop between columns and optimistic updates",
        "accessible combobox that follows the WAI-ARIA pattern",
        "offline-first form that syncs when the connection returns",
    ],
    "component5": [
        "collaborative whiteboard with real-time cursors",
        "spreadsheet grid with formulas and keyboard navigation",
        "node-based visual editor with zoom, pan and connections",
        "code editor with syntax highlighting and incremental parsing",
    ],
    "app": [
        "e-commerce storefront",
        "admin dashboard",
        "banking web app",
        "project management tool",
        "social media feed",
        "learning platform",
    ],
    "app5": [
        "real-time trading terminal",
        "browser-based video editor",
        "collaborative design tool",
        "live analytics dashboard",
    ],
    "scale": [
        "thousands of updates per second",
        "a million data points on screen",
        "hundreds of simultaneous collaborators",
        "very slow mobile devices",
    ],
    "constraint": [
        "",
        "",
        " that is keyboard accessible",
        " that works on mobile",
        " with TypeScript",
        " without any external libraries",
        " that supports dark mode",
        " with unit tests",
        " that meets WCAG 2.1 AA",
        " with smooth animations",
    ],
}

TEMPLATES = {"frontend_ui": (FRONTEND_TASKS, FRONTEND_SLOTS, FRONTEND_FRAMEWORKS)}


def _fill(task: str, fw: str, slots: dict[str, list[str]], rng: random.Random) -> str:
    values = {name: rng.choice(options) for name, options in slots.items()}
    return task.format(fw=fw, **values)


def generate(
    type_name: str, level: str, n: int, rng: random.Random, exclude: Collection[str] = ()
) -> list[Record]:
    """Up to n distinct template prompts for one cell. Returns fewer if the templates run out."""
    if type_name not in TEMPLATES:
        return []
    tasks, slots, frameworks = TEMPLATES[type_name]
    combos = list(itertools.product(tasks[level], frameworks))
    seen = {t.lower() for t in exclude}
    out: list[Record] = []
    misses = 0
    while len(out) < n and misses < 2000:
        task, fw = rng.choice(combos)
        text = _fill(task, fw, slots, rng)
        if text.lower() in seen:
            misses += 1
            continue
        seen.add(text.lower())
        out.append(
            Record(
                text=text,
                type_hint=type_name,
                level_hint=level,
                source=SOURCE,
                source_id=f"{type_name}-{level}-{exact_key(text)[:12]}",
                source_url="",
                licence=LICENCE,
                synthetic=True,
                extra={"republish": "prompts may be republished"},
            )
        )
    return out
