"""LLM-based patch generation.

Uses the LLM to analyze bugs and generate concrete patches.
"""

import json
import logging
from pathlib import Path
from typing import Optional

import re
import subprocess

from .config import DEFAULT_SETTINGS
from .llm import OllamaClient, extract_code_block
from . import workspaces


logger = logging.getLogger(__name__)


class PatchGeneratorLLM:
    """Generates patches using LLM analysis."""
    
    def __init__(
        self,
        workspace_path: str | Path,
        ollama_endpoint: str | None = None,
        model: str | None = None,
        timeout: float = 600.0,  # cloud inference with full file contents can be slow
    ):
        self.workspace_path = Path(workspace_path).resolve()
        # Endpoint and model come from Codey's settings (CODY_OLLAMA_PRIMARY_*), not constants.
        self.client = OllamaClient(endpoint=ollama_endpoint or DEFAULT_SETTINGS.ollama_primary_url, timeout=timeout)
        self.model = model or DEFAULT_SETTINGS.primary_model
    
    def generate_patches_for_bug(
        self,
        bug_title: str,
        bug_description: str,
        triage_result: dict,
        max_files_to_read: int = 2,
    ) -> list[dict]:
        """Generate patches for a bug using LLM.
        
        Args:
            bug_title: Bug report title
            bug_description: Bug report description
            triage_result: Triage artifact with subsystem info
            max_files_to_read: Maximum files to read for context
            
        Returns:
            List of patch operations
        """
        # Step 1: Get likely files from triage
        likely_files = list(triage_result.get("related_files", []))
        subsystems = triage_result.get("likely_subsystems", [])
        # What the report itself names (files, classes, functions) beats keyword-ranked triage files.
        named = self._files_named_in_report(f"{bug_title}\n{bug_description}")
        likely_files = named + [f for f in likely_files if f not in named]
        if named:
            max_files_to_read = max(max_files_to_read, min(len(named), 4))
        if not likely_files:
            likely_files = self._files_from_bug_text(f"{bug_title}\n{bug_description}")
        
        # Step 2: Read relevant files
        file_contents = self._read_relevant_files(
            likely_files[:max_files_to_read],
            subsystems,
        )
        
        logger.info(f"Read {len(file_contents)} files for context")
        
        # Step 3: Build LLM prompt
        prompt = self._build_patch_prompt(
            bug_title,
            bug_description,
            triage_result,
            file_contents,
            related=self._related_code(f"{bug_title}\n{bug_description}", list(file_contents)),
        )
        
        # Step 4: Call LLM, then refuse patches that lean on names that do not exist
        feedback = ""
        patches: list[dict] = []
        for attempt in range(2):
            logger.info("Calling LLM for patch generation...")
            response = self.client.chat(prompt + feedback, self.model)

            if not response.ok:
                logger.error(f"LLM call failed: {response.error}")
                return []

            # Step 5: Parse patches from response
            patches = self._fix_patch_paths(self._parse_patches(response.response))
            logger.info(f"Generated {len(patches)} patches from LLM")
            unknown = self._unknown_names(patches)
            if not unknown:
                return patches
            logger.warning(f"Patch uses names that do not exist: {unknown}")
            feedback = (
                "\n\nYour previous patch used " + ", ".join(unknown) + ", which do not exist in this repository and are "
                "not declared by the patch. Use only names that exist (see the files and Related Code above), or declare "
                "the new class in the patch itself. If there is no way to fix this with existing code, make the smallest "
                "change that is possible with the names that do exist.\n"
            )
        logger.warning("Giving up on patches that invent names")
        return []

    
    def _source_files(self) -> list[str]:
        out: list[str] = []
        for path in self.workspace_path.rglob("*"):
            if len(out) > 20000:
                break
            if not path.is_file() or path.suffix not in self._SOURCE_SUFFIXES:
                continue
            rel = path.relative_to(self.workspace_path)
            if any(part in self._SKIP_DIRS for part in rel.parts):
                continue
            out.append(str(rel))
        return out

    def _files_named_in_report(self, text: str, limit: int = 4) -> list[str]:
        """Files the report names directly: full paths, bare file names, or declared symbols.

        Symbols come from Codey's own knowledge index when it holds this repository.
        """
        found: list[str] = []

        def add(rel: str) -> None:
            if rel not in found and len(found) < limit:
                found.append(rel)

        files = None
        for match in re.findall(r"[\w./-]+\.(?:py|kt|java|cpp|h|js|ts)\b", text):
            candidate = match.lstrip("./")
            if (self.workspace_path / candidate).is_file():
                add(candidate)
                continue
            if files is None:
                files = self._source_files()
            base = candidate.rsplit("/", 1)[-1]
            hits = [f for f in files if f.rsplit("/", 1)[-1] == base]
            if len(hits) == 1:
                add(hits[0])
        try:
            from .knowledge import RepoIndex
            db = Path(DEFAULT_SETTINGS.task_store_path).parent / "knowledge" / f"{self.workspace_path.name}.db"
            if db.is_file():
                index = RepoIndex(self.workspace_path, db, read_only=True)
                names = set(re.findall(r"\b[A-Z][A-Za-z0-9]{4,}\b|\b[a-z]+[A-Z][A-Za-z0-9]+\b", text))
                for name in sorted(names, key=len, reverse=True):
                    paths = {row["path"] for row in index.find_symbol(name)
                             if "test" not in row["path"].lower() and "/cpp/include/" not in row["path"]}
                    if 0 < len(paths) <= 2:
                        for path in sorted(paths):
                            add(path)
        except Exception as exc:  # the index is a help, never a requirement
            logger.warning(f"Knowledge lookup failed: {exc}")
        return found

    _NEW_NAME = re.compile(r"\b[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+\b")

    def _unknown_names(self, patches: list[dict]) -> list[str]:
        """Type-like names a patch adds that exist neither in the repository nor in the patch's own declarations."""
        try:
            from .knowledge import RepoIndex
            db = Path(DEFAULT_SETTINGS.task_store_path).parent / "knowledge" / f"{self.workspace_path.name}.db"
            if not db.is_file():
                return []
            index = RepoIndex(self.workspace_path, db, read_only=True)
        except Exception as exc:
            logger.warning(f"Name check skipped: {exc}")
            return []
        declared = set()
        for patch in patches:
            declared.update(re.findall(r"\b(?:class|object|interface|typealias)\s+(\w+)", patch.get("new_content") or ""))
        unknown: list[str] = []
        for patch in patches:
            if not str(patch.get("file_path", "")).endswith((".kt", ".java")):
                continue
            before = set(self._NEW_NAME.findall(patch.get("old_content") or ""))
            for name in self._NEW_NAME.findall(patch.get("new_content") or ""):
                if name in before or name in declared or name in unknown:
                    continue
                if not index.find_symbol(name) and not self._name_in_workspace(name):
                    unknown.append(name)
        return unknown

    def _name_in_workspace(self, name: str) -> bool:
        """A library or framework type is not in the index; accept a name the repository's code already uses."""
        done = subprocess.run(["grep", "-rlw", "--include=*.kt", "--include=*.java", "-m", "1", name, str(self.workspace_path)],
                              capture_output=True, text=True)
        return bool(done.stdout.strip())

    _TYPE_KINDS = ("class", "interface", "object", "struct", "enum")

    @staticmethod
    def _is_test_path(path: str) -> bool:
        low = path.lower()
        return "/test/" in low or "/androidtest/" in low or low.startswith("tests/") or "/tests/" in low

    def _related_code(self, text: str, read_files: list[str], limit: int = 30) -> str:
        """Facts from Codey's index the model cannot get from the files alone: what implements the types
        the report names, what sits beside the files being changed, and which named things do not exist."""
        try:
            from .knowledge import RepoIndex
            db = Path(DEFAULT_SETTINGS.task_store_path).parent / "knowledge" / f"{self.workspace_path.name}.db"
            if not db.is_file():
                return ""
            index = RepoIndex(self.workspace_path, db, read_only=True)
            names = re.findall(r"\b[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+\b|\b[a-z]+(?:[A-Z][A-Za-z0-9]+)+\b", text)
            seen: list[str] = []
            for name in names:
                if name not in seen:
                    seen.append(name)
            facts: list[str] = []
            missing: list[str] = []
            for name in seen[:12]:
                declared = [r for r in index.find_symbol(name) if not self._is_test_path(r["path"])]
                if not declared:
                    if not index.find_symbol(name):
                        missing.append(name)
                    continue
                for row in declared[:2]:
                    line = f"- {row['kind']} {name} is declared in {row['path']}"
                    parents = index.supertypes_of(name) if row["kind"] in self._TYPE_KINDS else []
                    if parents:
                        line += f"; it extends/implements {', '.join(parents)}"
                    facts.append(line)
                    for target in ([name] if row["kind"] == "interface" or index.implementers(name) else []) + parents:
                        impls = [i for i in index.implementers(target) if not self._is_test_path(i["path"])]
                        if impls:
                            shown = ", ".join(f"{i['name']} ({i['path']})" for i in impls[:8])
                            facts.append(f"  - non-test types that implement/extend {target}: {shown}")
                            if len(impls) == 1:
                                facts.append(f"  - {impls[0]['name']} is the ONLY non-test implementation of {target} in the repository")
                        elif target != name or row["kind"] == "interface":
                            facts.append(f"  - NO non-test type in this repository implements/extends {target} other than those named above")
            for path in read_files[:3]:
                folder = path.rsplit("/", 1)[0] if "/" in path else ""
                siblings = sorted({r["name"] for r in index._db.execute(
                    "SELECT name FROM symbols WHERE path LIKE ? AND kind IN ('class','interface','object') AND path NOT LIKE ?",
                    (f"{folder}/%", f"{folder}/%/%"))})[:limit]
                if siblings:
                    facts.append(f"- other types in {folder or '.'}: {', '.join(siblings)}")
            if missing:
                facts.append("- the report mentions these names, but they are NOT declared anywhere in the current code: "
                             + ", ".join(missing[:8]))
            if not facts:
                return ""
            return "\n## Related Code (from an index of the current repository)\n" + "\n".join(facts) + "\n"
        except Exception as exc:  # the index is a help, never a requirement
            logger.warning(f"Related-code lookup failed: {exc}")
            return ""

    def _fix_patch_paths(self, patches: list[dict]) -> list[dict]:
        """Models often invent a directory prefix. Re-point to the real file when the name is unique."""
        files = None
        fixed: list[dict] = []
        for patch in patches:
            path = str(patch.get("file_path", ""))
            if patch.get("operation_type") in ("modify", "delete") and path and not (self.workspace_path / path).is_file():
                if files is None:
                    files = self._source_files()
                base = path.rsplit("/", 1)[-1]
                hits = [f for f in files if f.rsplit("/", 1)[-1] == base]
                if len(hits) == 1:
                    logger.info(f"Patch path {path} corrected to {hits[0]}")
                    patch = {**patch, "file_path": hits[0]}
                else:
                    logger.warning(f"Dropping patch for {path}: no such file ({len(hits)} name matches)")
                    continue
            fixed.append(patch)
        return fixed

    _SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "build", "dist", ".gradle", ".cxx"}
    _SOURCE_SUFFIXES = {".py", ".kt", ".java", ".cpp", ".h", ".js", ".ts"}

    def _files_from_bug_text(self, text: str, limit: int = 3) -> list[str]:
        """Pick files for context when triage found none.

        First, paths the report names (for example "demo/labels.py"). Then source files
        whose name or path shares words with the report, then the files that mention the
        report's quoted phrases. Small files only, so the prompt stays reasonable.
        """
        found: list[str] = []

        def add(rel: str) -> None:
            if rel not in found and len(found) < limit:
                found.append(rel)

        for match in re.findall(r"[\w./-]+\.(?:py|kt|java|cpp|h|js|ts)\b", text):
            candidate = match.lstrip("./")
            if (self.workspace_path / candidate).is_file():
                add(candidate)

        words = {w.lower() for w in re.findall(r"[A-Za-z_]{4,}", text)}
        quoted = [q for q in re.findall(r"[\"'`]([^\"'`]{4,60})[\"'`]", text)]
        scored: list[tuple[int, str]] = []
        for path in self.workspace_path.rglob("*"):
            if len(scored) > 4000:
                break
            if not path.is_file() or path.suffix not in self._SOURCE_SUFFIXES:
                continue
            if any(part in self._SKIP_DIRS for part in path.relative_to(self.workspace_path).parts):
                continue
            try:
                if path.stat().st_size > 60_000:
                    continue
                rel = str(path.relative_to(self.workspace_path))
                score = sum(2 for w in words if w in rel.lower())
                body = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            score += sum(3 for q in quoted if q in body)
            if score and not rel.startswith("tests/") and "/test" not in rel:
                scored.append((score, rel))
        for _, rel in sorted(scored, key=lambda item: (-item[0], item[1])):
            add(rel)
        return found

    def _read_relevant_files(
        self,
        likely_files: list[str],
        subsystems: list[dict],
    ) -> dict[str, str]:
        """Read content of relevant files.
        
        Args:
            likely_files: Files identified in triage
            subsystems: Subsystems identified in triage
            
        Returns:
            Dict of file_path -> content
        """
        file_contents = {}
        
        # Read likely files directly (bypass workspace boundary for reading)
        for file_path in likely_files:
            try:
                full_path = self.workspace_path / file_path
                if full_path.exists():
                    file_contents[file_path] = full_path.read_text(encoding="utf-8")
            except Exception as e:
                logger.warning(f"Failed to read {file_path}: {e}")
        
        # If no files identified, search for relevant files based on subsystems
        if not file_contents and subsystems:
            for subsystem in subsystems[:2]:
                search_terms = subsystem.get("signals", [])
                for term in search_terms[:3]:
                    try:
                        search_result = workspaces.search_workspace(
                            str(self.workspace_path),
                            pattern=term.split()[0] if term else "",  # First word
                            file_pattern="*.py",
                        )
                        if search_result and "results" in search_result:
                            for result in search_result["results"][:2]:
                                file_path = result.get("file", "")
                                if file_path and file_path not in file_contents:
                                    full_path = self.workspace_path / file_path
                                    if full_path.exists():
                                        file_contents[file_path] = full_path.read_text(encoding="utf-8")
                    except Exception as e:
                        logger.warning(f"Search failed: {e}")
        
        return file_contents
    
    def _build_patch_prompt(
        self,
        bug_title: str,
        bug_description: str,
        triage_result: dict,
        file_contents: dict[str, str],
        related: str = "",
    ) -> str:
        """Build LLM prompt for patch generation.
        
        Args:
            bug_title: Bug report title
            bug_description: Bug report description
            triage_result: Triage artifact
            file_contents: Content of relevant files
            
        Returns:
            LLM prompt string
        """
        # Build file context
        files_context = "\n\n".join([
            f"### File: {file_path}\n```python\n{content}\n```"
            for file_path, content in file_contents.items()
        ])
        
        # Build triage context
        subsystems = triage_result.get("likely_subsystems", [])
        top_subsystem = subsystems[0]["label"] if subsystems else "unknown"
        confidence = triage_result.get("confidence", 0.5)
        
        prompt = f"""You are a senior software engineer fixing a bug. Generate a concrete patch.

## Bug Report
**Title:** {bug_title}
**Description:** {bug_description}

## Triage Analysis
**Likely Subsystem:** {top_subsystem}
**Confidence:** {confidence:.0%}

## Relevant Files
{files_context if files_context else "No files were identified. Make your best guess based on the bug description."}
{related}
## Task
Generate a concrete patch to fix this bug. You MUST:

1. Identify the specific file(s) to modify
2. Identify the specific line(s) to change
3. Show the OLD code (what to remove)
4. Show the NEW code (what to add)

## Output Format
Generate patches in unified diff format:

```diff
--- a/path/to/file.py
+++ b/path/to/file.py
@@ -line,count +line,count @@
-old code to remove
+new code to add
```

## Requirements
- Patches must be complete and syntactically correct
- Include enough context to locate the change
- Only change what's necessary to fix the bug
- Only use classes, functions and files that appear in the files above or in the Related Code section. Never invent a name; if the fix needs something that does not exist, add it in the patch
- If unsure, make a reasonable guess and note it

Generate the patch now:"""
        
        return prompt
    
    def _parse_patches(self, llm_response: str) -> list[dict]:
        """Parse patches from LLM response.
        
        Args:
            llm_response: LLM response text
            
        Returns:
            List of patch operations
        """
        patches = []
        
        # Extract diff blocks
        diff_pattern = r"```diff\n(.*?)```"
        import re
        diff_blocks = re.findall(diff_pattern, llm_response, re.DOTALL)
        
        for diff_text in diff_blocks:
            patch = self._parse_diff(diff_text)
            if patch:
                patches.append(patch)
        
        # If no diff format, try to extract file and changes
        if not patches:
            patch = self._parse_loose_changes(llm_response)
            if patch:
                patches.append(patch)
        
        return patches
    
    def _parse_diff(self, diff_text: str) -> dict | None:
        """Parse a unified diff into a patch operation.
        
        Args:
            diff_text: Unified diff text
            
        Returns:
            Patch operation dict or None
        """
        lines = diff_text.strip().split("\n")
        
        file_path = None
        old_lines = []
        new_lines = []
        
        for line in lines:
            if line.startswith("--- a/"):
                file_path = line[6:]
            elif line.startswith("+++ b/"):
                pass  # Already have file path
            elif line.startswith("-"):
                old_lines.append(line[1:])
            elif line.startswith("+"):
                new_lines.append(line[1:])
        
        if file_path and (old_lines or new_lines):
            return {
                "operation_type": "modify",
                "file_path": file_path,
                "old_content": "\n".join(old_lines) if old_lines else None,
                "new_content": "\n".join(new_lines) if new_lines else None,
                "description": "LLM-generated patch",
            }
        
        return None
    
    def _parse_loose_changes(self, response: str) -> dict | None:
        """Parse loose change descriptions from LLM.
        
        Args:
            response: LLM response text
            
        Returns:
            Patch operation dict or None
        """
        # Look for patterns like "change file.py line X from A to B"
        import re
        
        # Pattern: file name
        file_match = re.search(r"file[:\s]+([^\s\n]+\.py)", response, re.IGNORECASE)
        if not file_match:
            return None
        
        file_path = file_match.group(1)
        
        # Pattern: old -> new
        change_match = re.search(r"from\s+`?([^`]+)`?\s+to\s+`?([^`]+)`?", response)
        if change_match:
            return {
                "operation_type": "modify",
                "file_path": file_path,
                "old_content": change_match.group(1).strip(),
                "new_content": change_match.group(2).strip(),
                "description": "LLM-generated patch",
            }
        
        return None
