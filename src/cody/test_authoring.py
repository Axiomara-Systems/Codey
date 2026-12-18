"""Codey writes the regression test a fix is judged by, when the project has none that reaches the changed code.

A fix nobody can test stays "unproven".  Rather than stop there, Codey asks the model for one small JVM unit test
that pins the behaviour the bug report describes, adds it to the fix branch, and lets the ordinary before/after
comparison decide: a test that fails on the old code and passes on the new is the proof (and ships with the PR).
The model never chooses the file name or package; both come from the changed file, so a hallucinated path cannot
land a test somewhere it will not run.
"""
from __future__ import annotations

import re
from pathlib import Path

from .llm import OllamaClient
from .config import DEFAULT_SETTINGS

PACKAGE = re.compile(r"^\s*package\s+([\w.]+)", re.MULTILINE)
CODE_BLOCK = re.compile(r"```(?:kotlin|kt|java)?\n(.*?)```", re.DOTALL)
MAX_SOURCE_CHARS = 14000
MAX_EXAMPLE_CHARS = 5000


def test_target(workspace: Path, changed: str, module_dir: str) -> tuple[str, str, str]:
    """(path relative to the workspace, package, class name) for the generated test."""
    text = (workspace / changed).read_text(encoding="utf-8", errors="replace")
    match = PACKAGE.search(text)
    package = match.group(1) if match else ""
    name = f"{Path(changed).stem}FixRegressionTest"
    base = Path(module_dir) / "src" / "test" / ("java" if "/src/main/java/" in "/" + changed else "kotlin")
    folder = base / package.replace(".", "/")
    return str(folder / f"{name}.kt"), package, name


def find_example(workspace: Path, module_dir: str) -> str:
    root = workspace / module_dir / "src" / "test"
    if root.is_dir():
        for path in sorted(root.rglob("*Test.kt")):
            text = path.read_text(encoding="utf-8", errors="replace")
            if "@Test" in text and len(text) < MAX_EXAMPLE_CHARS:
                return text
    return ""


def build_prompt(bug: dict, diff: str, source: str, package: str, name: str, example: str, feedback: str) -> str:
    return (
        "You write one JVM unit test (Kotlin, JUnit 4) that proves a bug fix.\n\n"
        f"Bug report title: {bug.get('title', '')}\n"
        f"Bug report:\n{bug.get('description', '')}\n\n"
        f"The fix (unified diff):\n{diff[:6000]}\n\n"
        f"The changed file after the fix:\n```\n{source[:MAX_SOURCE_CHARS]}\n```\n\n"
        + (f"An existing test in this module, for style and available libraries:\n```kotlin\n{example}\n```\n\n" if example else "")
        + f"Requirements:\n"
        f"- package {package or '(none)'}; one class named {name}; at least one @Test method.\n"
        "- The test must FAIL on the code before the fix and PASS on the code after it, and it must test the behaviour the "
        "report describes, not just that the code runs.\n"
        "- It runs on the JVM with no device and no Android framework. Use only classes that exist in the file above or the "
        "same repository. Reflection is fine to check a declaration (for example the parameter type of a method) when the "
        "code cannot be constructed without a framework.\n"
        "- Reply with ONLY the complete Kotlin file in one ```kotlin code block.\n"
        + (f"\nYour previous attempt did not work: {feedback}\nFix that.\n" if feedback else "")
    )


def parse_test(response: str, package: str, name: str) -> str | None:
    blocks = CODE_BLOCK.findall(response or "")
    for block in blocks:
        if f"class {name}" in block and "@Test" in block:
            if package and f"package {package}" not in block:
                block = f"package {package}\n\n" + PACKAGE.sub("", block, count=1).lstrip()
            return block.strip() + "\n"
    return None


def generate(workspace: Path, changed: str, module_dir: str, bug: dict, diff: str, feedback: str = "",
             client: OllamaClient | None = None, model: str | None = None) -> tuple[str, str] | None:
    """(relative path, file content), or None when the model gave nothing usable."""
    path, package, name = test_target(workspace, changed, module_dir)
    source = (workspace / changed).read_text(encoding="utf-8", errors="replace")
    prompt = build_prompt(bug, diff, source, package, name, find_example(workspace, module_dir), feedback)
    llm = client or OllamaClient(endpoint=DEFAULT_SETTINGS.ollama_primary_url, timeout=600.0)
    answer = llm.chat(prompt, model or DEFAULT_SETTINGS.primary_model)
    if not answer.ok:
        return None
    content = parse_test(answer.response, package, name)
    return (path, content) if content else None
