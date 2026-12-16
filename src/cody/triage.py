"""Read-only bug-report normalization and triage helpers for Codey."""

from __future__ import annotations

from pathlib import Path
import time

from . import workspaces

NOISE_PATH_SEGMENTS = {
    ".cxx",
    ".gradle",
    "build",
    "generated",
    "intermediates",
    "kapt",
    "lint-cache",
}
BUG_REPORT_NOISE_PREFIXES = (
    "alfred bug report",
    "reported at:",
    "assistant name:",
    "origin:",
    "diagnostics",
    "- app version:",
    "- package:",
    "- device:",
    "- android:",
    "- orty configured:",
    "- orty client auth present:",
    "- orty base url:",
)
BUG_REPORT_SECTION_PREFIXES = (
    "summary:",
    "recent conversation",
)

SUBSYSTEMS = {
    "speech_recognition": {
        "label": "Speech Recognition",
        "keywords": [
            "wake word",
            "wake",
            "hands free",
            "listening",
            "recognizer",
            "start voice",
            "no voice hits",
            "voice hits",
            "mic",
            "follow up",
            "heard me",
        ],
        "file_terms": ["speech", "wake", "recognizer", "listening", "voice"],
        "search_terms": ["wake", "recognizer", "voice", "listening"],
        "next_step": "Inspect recognizer session ownership and reproduce in both background wake and active conversation flows.",
    },
    "overlay_ui": {
        "label": "Overlay UI",
        "keywords": [
            "overlay",
            "lock screen",
            "full screen",
            "chat behind",
            "spinner",
            "heads up",
        ],
        "file_terms": ["overlay", "assistantoverlay", "fullscreen"],
        "search_terms": ["overlay", "showWhenLocked", "fullScreenIntent"],
        "next_step": "Reproduce from another foreground app and from the lock screen to compare launch behavior.",
    },
    "conversation_ui": {
        "label": "Conversation UI",
        "keywords": [
            "scroll",
            "rotation",
            "bottom",
            "chat history",
            "composer",
            "main chat",
            "red try again",
        ],
        "file_terms": ["mainactivity", "conversation", "chat", "settingsscreen"],
        "search_terms": ["scroll", "rotation", "conversation", "listening"],
        "next_step": "Reproduce in main chat, rotate the device, and inspect list-state persistence and follow-up timing.",
    },
    "location_navigation": {
        "label": "Location and Navigation",
        "keywords": [
            "nearest",
            "location",
            "where am i",
            "where are we",
            "walmart",
            "gas station",
            "navigate",
            "maps",
            "ogden",
            "full address",
            "address",
        ],
        "file_terms": ["location", "navigation", "maps", "destination", "resolver"],
        "search_terms": ["location", "nearest", "navigation", "maps"],
        "next_step": "Reproduce with location permission granted, verify current-location lookup, and inspect nearby-query normalization before map launch.",
    },
    "bug_reporting": {
        "label": "Bug Reporting",
        "keywords": [
            "bug report",
            "report a bug",
            "blank email",
            "crash report",
            "report it",
            "email draft",
        ],
        "file_terms": ["bugreport", "recovery"],
        "search_terms": ["bug report", "email draft", "report a bug"],
        "next_step": "Exercise both the email-draft path and the internal-copy path, then compare what metadata actually persists.",
    },
    "orty_integration": {
        "label": "Orty Integration",
        "keywords": [
            "orty",
            "cloud fallback",
            "lookup",
            "source link",
            "smart home",
            "connection failed",
            "auth",
        ],
        "file_terms": ["orty", "gateway", "retrofit", "supervisor", "smart"],
        "search_terms": ["orty", "retrofit", "fallback", "auth"],
        "next_step": "Confirm service connectivity, auth state, and provider fallback behavior before chasing UI symptoms.",
    },
    "local_llm_runtime": {
        "label": "Local LLM Runtime",
        "keywords": [
            "llama",
            "ggml",
            "crash",
            "offline mode",
            "context window",
            "keep going",
            "favorite dnd character",
            "native",
        ],
        "file_terms": ["llama", "llm", "ggml", "local"],
        "search_terms": ["llama", "ggml", "context", "local model"],
        "next_step": "Reproduce with the local model path isolated, capture native traces, and verify token/context handling before widening the fix scope.",
    },
    "runtime_status": {
        "label": "Runtime and Status",
        "keywords": [
            "docker",
            "wsl",
            "status",
            "health",
            "sandbox",
            "degraded",
            "runtime",
        ],
        "file_terms": ["runtime", "status", "sandbox", "docker"],
        "search_terms": ["docker", "runtime", "status", "sandbox"],
        "next_step": "Check dependency detection first, then confirm the health surface matches the actual execution path.",
    },
    "conversation_quality": {
        "label": "Conversation Quality",
        "keywords": [
            "friendly chat",
            "creative",
            "web browser",
            "d&d",
            "2*8",
            "text book",
            "sarcastic",
            "play games",
        ],
        "file_terms": ["conversation", "quickreply", "heuristics", "runtime"],
        "search_terms": ["conversation", "quick", "heuristic", "reply"],
        "next_step": "Inspect quick-reply and lookup-routing heuristics, then test whether the prompt stayed local, escalated, or drifted into web lookup.",
    },
}


def normalize_bug_report_payload(
    raw_payload: dict | None,
    *,
    source_product: str,
    title: str,
    description: str,
    conversation_id: str,
    workspace_ref: str,
    repo_ref: str,
    attachments: list[str],
) -> dict:
    """Normalize incoming bug-report data into a stable structure."""

    if raw_payload is None:
        payload = {}
    elif isinstance(raw_payload, dict):
        payload = dict(raw_payload)
    else:
        raise ValueError("task_payload must be an object")

    top_level_attachments = [item.strip() for item in attachments if item.strip()]
    payload_attachments = payload.get("attachments") or []
    if not isinstance(payload_attachments, list):
        raise ValueError("task_payload.attachments must be a list")

    merged_attachments = _dedupe(
        top_level_attachments + [str(item).strip() for item in payload_attachments if str(item).strip()]
    )

    return {
        "source_product": source_product.strip() or "unknown",
        "title": title.strip(),
        "description": description.strip(),
        "report_text": _normalize_multiline(
            payload.get("report_text")
            or payload.get("observed_behavior")
            or description
        ),
        "build_version": str(
            payload.get("build_version")
            or payload.get("build")
            or payload.get("app_version")
            or payload.get("version")
            or ""
        ).strip(),
        "environment": _normalize_environment(payload.get("environment"), payload),
        "logs": _normalize_multiline(
            payload.get("logs")
            or payload.get("log_excerpt")
            or payload.get("stack_trace")
            or payload.get("stacktrace")
        ),
        "reproduction_notes": _normalize_multiline(
            payload.get("reproduction_notes")
            or payload.get("steps_to_reproduce")
            or payload.get("steps")
        ),
        "expected_behavior": _normalize_multiline(payload.get("expected_behavior")),
        "conversation_id": conversation_id.strip(),
        "workspace_ref": workspace_ref.strip(),
        "repo_ref": repo_ref.strip(),
        "attachments": merged_attachments,
    }


def triage_task(task: dict, *, allowed_workspace_roots: list[str | Path] | None = None) -> dict:
    """Produce a structured triage artifact for any task type.
    
    Handles:
    - bug_report: Technical triage with subsystem ranking
    - feature_request: Requirements analysis, scope assessment
    - planning_task: Goal clarification, milestone breakdown
    - architecture_review: System analysis, trade-off identification
    - refactoring: Impact analysis, risk assessment
    - new_project: Scaffolding requirements, tech stack recommendations
    - general_coding: Intent classification, tool selection
    """
    task_type = task.get("task_type", "general_coding")
    
    # Route to specialized triage based on task type
    if task_type == "bug_report":
        return triage_bug_report(task, allowed_workspace_roots=allowed_workspace_roots)
    
    # For all other task types, use general triage
    return triage_general_task(task, allowed_workspace_roots=allowed_workspace_roots)


def triage_general_task(task: dict, *, allowed_workspace_roots: list[str | Path] | None = None) -> dict:
    """Produce a structured triage artifact for non-bug tasks.
    
    Args:
        task: Task dict with task_type, title, description, task_payload
        allowed_workspace_roots: Allowed workspace paths
        
    Returns:
        Structured triage artifact
    """
    normalized = dict(task.get("task_payload") or {})
    task_type = task.get("task_type", "general_coding")
    
    # Analyze task type and extract requirements
    requirements = _extract_requirements(normalized)
    scope = _assess_scope(normalized)
    confidence = _compute_general_confidence(task_type, normalized, requirements)
    
    # Collect workspace context if available
    workspace_context, related_files, _, workspace_gap = _collect_workspace_context(
        normalized,
        [],  # No subsystem ranking for general tasks
        allowed_workspace_roots=allowed_workspace_roots,
    )
    
    evidence_gaps = _build_general_evidence_gaps(task_type, requirements, workspace_gap)
    
    return {
        "artifact_type": "task_triage",
        "generated_at": _now_ms(),
        "read_only": True,
        "task_id": task["task_id"],
        "task_type": task_type,
        "summary": _build_general_summary(task_type, normalized, requirements),
        "confidence": confidence,
        "scope": scope,
        "requirements": requirements,
        "normalized_report": normalized,
        "workspace_context": workspace_context,
        "related_files": related_files,
        "evidence_gaps": evidence_gaps,
        "recommended_next_step": _build_general_next_step(task_type, scope, evidence_gaps),
    }


def triage_bug_report(
    task: dict,
    *,
    allowed_workspace_roots: list[str | Path] | None = None,
) -> dict:
    """Produce a structured, read-only bug-triage artifact.
    
    CRITICAL REQUIREMENT:
    If confidence < 75%, Codey MUST provide an explicit tracing plan:
    - What files/directories he'll trace
    - In what order
    - Why each trace is relevant
    - What evidence he's looking for
    
    Vague "unknown subsystem" analysis is NOT acceptable.
    """
    normalized = dict(task.get("task_payload") or {})
    ranked = _rank_subsystems(normalized)
    top_candidates = ranked[:3] if ranked else [_fallback_subsystem()]

    workspace_context, related_files, relevant_tests, workspace_gap = _collect_workspace_context(
        normalized,
        top_candidates,
        allowed_workspace_roots=allowed_workspace_roots,
    )
    confidence = _compute_confidence(normalized, top_candidates, related_files, workspace_gap)
    evidence_gaps = _build_evidence_gaps(normalized, confidence, workspace_gap, related_files)
    
    # CRITICAL: If confidence is low, generate explicit tracing plan
    tracing_plan = None
    if confidence < 0.75 or not related_files:
        tracing_plan = _generate_tracing_plan(
            normalized=normalized,
            top_candidates=top_candidates,
            workspace_context=workspace_context,
            evidence_gaps=evidence_gaps,
        )

    return {
        "artifact_type": "bug_triage",
        "generated_at": _now_ms(),
        "read_only": True,
        "task_id": task["task_id"],
        "task_type": task["task_type"],
        "summary": _build_summary(normalized, top_candidates),
        "confidence": confidence,
        "likely_subsystems": top_candidates,
        "normalized_report": normalized,
        "workspace_context": workspace_context,
        "related_files": related_files,
        "relevant_tests": relevant_tests,
        "reproduction_plan": _build_reproduction_plan(normalized, top_candidates),
        "evidence_gaps": evidence_gaps,
        "recommended_next_step": _build_next_step(top_candidates, related_files, evidence_gaps),
        "tracing_plan": tracing_plan,  # REQUIRED when confidence < 75%
    }


def _rank_subsystems(normalized: dict) -> list[dict]:
    score_map: dict[str, float] = {}
    signal_map: dict[str, list[str]] = {}
    sources = [
        ("title", normalized.get("title", ""), 4.0),
        ("description", normalized.get("description", ""), 3.0),
        ("report_text", _sanitize_bug_report_text(normalized.get("report_text", "")), 2.0),
        ("logs", _sanitize_bug_report_text(normalized.get("logs", "")), 1.0),
        ("reproduction_notes", normalized.get("reproduction_notes", ""), 2.0),
        ("expected_behavior", normalized.get("expected_behavior", ""), 2.0),
        ("environment", " ".join(str(value) for value in normalized.get("environment", {}).values()), 1.0),
    ]

    for subsystem_id, spec in SUBSYSTEMS.items():
        for keyword in spec["keywords"]:
            for source_name, text, weight in sources:
                lowered = str(text).lower()
                if keyword in lowered:
                    score_map[subsystem_id] = score_map.get(subsystem_id, 0.0) + weight
                    signal = f"{keyword} ({source_name})"
                    signal_map.setdefault(subsystem_id, [])
                    if signal not in signal_map[subsystem_id]:
                        signal_map[subsystem_id].append(signal)

    ranked: list[dict] = []
    for subsystem_id, score in score_map.items():
        ranked.append(
            {
                "subsystem_id": subsystem_id,
                "label": SUBSYSTEMS[subsystem_id]["label"],
                "score": round(score, 2),
                "signals": signal_map.get(subsystem_id, [])[:6],
            }
        )

    ranked.sort(key=lambda item: (-item["score"], item["subsystem_id"]))
    return ranked


def _fallback_subsystem() -> dict:
    return {
        "subsystem_id": "general_triage",
        "label": "General Triage",
        "score": 0,
        "signals": [],
    }


def _collect_workspace_context(
    normalized: dict,
    candidates: list[dict],
    *,
    allowed_workspace_roots: list[str | Path] | None,
) -> tuple[dict | None, list[str], list[str], str]:
    workspace_ref = str(normalized.get("workspace_ref", "")).strip()
    if not workspace_ref:
        return None, [], [], "No workspace attached for code inspection."

    try:
        workspace_context = workspaces.inspect_workspace(
            workspace_ref,
            allowed_roots=allowed_workspace_roots,
        )
        tree = workspaces.list_workspace_tree(
            workspace_ref,
            max_depth=16,
            limit=10000,
            allowed_roots=allowed_workspace_roots,
        )
        tests = workspaces.discover_workspace_tests(
            workspace_ref,
            limit=200,
            allowed_roots=allowed_workspace_roots,
        )
    except (
        FileNotFoundError,
        NotADirectoryError,
        ValueError,
        workspaces.WorkspaceBoundaryError,
    ) as exc:
        return None, [], [], str(exc)

    related_files: list[tuple[int, str]] = []
    relevant_tests: list[tuple[int, str]] = []
    seen_files: set[str] = set()
    seen_tests: set[str] = set()

    for candidate in candidates:
        spec = SUBSYSTEMS.get(candidate["subsystem_id"])
        if spec is None:
            continue
        file_terms = spec["file_terms"]
        for entry in tree["entries"]:
            path = entry["path"]
            if entry["type"] != "file":
                continue
            lowered = path.lower()
            if _path_is_noise(path):
                continue
            if any(term in lowered for term in file_terms) and _is_code_candidate(path) and path not in seen_files:
                related_files.append((_path_priority(path), path))
                seen_files.add(path)
        for path in tests["tests"]:
            lowered = path.lower()
            if _path_is_noise(path):
                continue
            if any(term in lowered for term in file_terms) and _is_code_candidate(path) and path not in seen_tests:
                relevant_tests.append((_path_priority(path), path))
                seen_tests.add(path)
        for term in spec["search_terms"][:3]:
            results = workspaces.search_workspace(
                workspace_ref,
                term,
                limit=6,
                allowed_roots=allowed_workspace_roots,
            )
            for match in results["matches"]:
                path = match["path"]
                if _path_is_noise(path):
                    continue
                if _is_code_candidate(path) and path not in seen_files:
                    related_files.append((_path_priority(path), path))
                    seen_files.add(path)
    sorted_related_files = [path for _, path in sorted(related_files, key=lambda item: (item[0], item[1]))]
    sorted_relevant_tests = [path for _, path in sorted(relevant_tests, key=lambda item: (item[0], item[1]))]
    return workspace_context, sorted_related_files[:12], sorted_relevant_tests[:8], ""


def _compute_confidence(
    normalized: dict,
    candidates: list[dict],
    related_files: list[str],
    workspace_gap: str,
) -> float:
    top_score = candidates[0]["score"] if candidates else 0
    second_score = candidates[1]["score"] if len(candidates) > 1 else 0
    confidence = 0.35 + min(0.25, top_score * 0.06)
    if normalized.get("logs"):
        confidence += 0.08
    if normalized.get("reproduction_notes"):
        confidence += 0.05
    if normalized.get("build_version"):
        confidence += 0.04
    if related_files:
        confidence += 0.10
    if workspace_gap:
        confidence -= 0.04
    if second_score and abs(top_score - second_score) <= 1:
        confidence -= 0.08
    return max(0.25, min(0.95, round(confidence, 2)))


def _build_summary(normalized: dict, candidates: list[dict]) -> str:
    product = normalized.get("source_product", "unknown").strip() or "unknown"
    title = normalized.get("title", "").strip() or "Bug report"
    top = candidates[0]["label"] if candidates else "General Triage"
    return f"{product.capitalize()} bug '{title}' most likely belongs to {top.lower()}."


def _build_reproduction_plan(normalized: dict, candidates: list[dict]) -> list[str]:
    plan = [
        "Confirm the reported behavior on the referenced build and note whether it is reproducible every time.",
    ]
    top_id = candidates[0]["subsystem_id"] if candidates else "general_triage"
    if top_id == "speech_recognition":
        plan.append("Reproduce once from background wake and once from the active conversation surface to compare recognizer ownership.")
        plan.append("Capture recognizer lifecycle logs around the missed capture or failure state.")
    elif top_id == "overlay_ui":
        plan.append("Reproduce from another foreground app and again from the lock screen to compare promotion behavior.")
        plan.append("Capture which activity or notification path launched immediately before the UI symptom.")
    elif top_id == "conversation_ui":
        plan.append("Reproduce while already at the bottom of the conversation, then rotate the device and note whether the list re-anchors.")
        plan.append("Capture whether a follow-up listen was expected, active, or already exhausted when the issue appeared.")
    elif top_id == "location_navigation":
        plan.append("Repeat the query with location permission granted and note whether current-location lookup succeeded.")
        plan.append("Compare the normalized nearby query to the actual map destination that launched.")
    elif top_id == "bug_reporting":
        plan.append("Trigger the bug-report flow with Orty connected, then again with the mail client unavailable if possible.")
        plan.append("Compare the internal-copy payload to the visible email draft fields.")
    elif top_id == "orty_integration":
        plan.append("Confirm current service connectivity, auth state, and whether cloud fallback was eligible at the time of failure.")
        plan.append("Capture the upstream provider outcome and the final fallback/provider that produced the user-visible reply.")
    elif top_id == "local_llm_runtime":
        plan.append("Reproduce with the local model path isolated from remote fallback so the failing runtime is clear.")
        plan.append("Capture the native trace or error output immediately around the crash or refusal.")
    elif top_id == "runtime_status":
        plan.append("Check the dependency that status reported as degraded and compare it to the actual execution path.")
        plan.append("Verify whether the same capability still works through the normal API or CLI path.")
    else:
        plan.append("Capture the smallest reliable prompt or sequence that triggers the issue.")
        plan.append("Collect the visible response, relevant logs, and whether a remote fallback was active.")

    if normalized.get("reproduction_notes"):
        plan.append("Compare the observed run to the supplied reproduction notes and record any drift.")
    return plan


def _build_evidence_gaps(
    normalized: dict,
    confidence: float,
    workspace_gap: str,
    related_files: list[str],
) -> list[str]:
    gaps: list[str] = []
    if not normalized.get("build_version"):
        gaps.append("Build or version information is missing.")
    if not _environment_has_signal(normalized.get("environment", {})):
        gaps.append("Environment details are minimal.")
    if not normalized.get("reproduction_notes"):
        gaps.append("Reproduction notes are missing.")
    if not normalized.get("logs"):
        gaps.append("No logs or crash traces were attached.")
    if workspace_gap:
        gaps.append(workspace_gap)
    elif not related_files:
        gaps.append("Workspace inspection did not surface likely target files yet.")
    if confidence < 0.55:
        gaps.append("The report is still broad enough that subsystem confidence is limited.")
    return gaps


def _build_next_step(candidates: list[dict], related_files: list[str], evidence_gaps: list[str]) -> str:
    if evidence_gaps:
        first_gap = evidence_gaps[0]
        if "logs" in first_gap.lower():
            return "Collect one fresh reproduction with logs attached before widening the investigation."
    top_id = candidates[0]["subsystem_id"] if candidates else "general_triage"
    spec = SUBSYSTEMS.get(top_id)
    if spec is None:
        return "Review the report, narrow the reproduction, and attach a workspace before assigning a fix plan."
    if related_files:
        return f"{spec['next_step']} Start with {related_files[0]}."
    return spec["next_step"]


def _normalize_environment(value, raw_payload: dict) -> dict:
    env: dict[str, str] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            text = str(item).strip()
            if text:
                env[str(key).strip()] = text
    elif value:
        text = str(value).strip()
        if text:
            env["summary"] = text

    for source_key, target_key in (
        ("mode", "mode"),
        ("device", "device"),
        ("platform", "platform"),
        ("android_version", "android_version"),
        ("os_version", "os_version"),
        ("network", "network"),
    ):
        if target_key not in env:
            text = str(raw_payload.get(source_key, "")).strip()
            if text:
                env[target_key] = text
    return env


def _normalize_multiline(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        items = [str(item).strip() for item in value if str(item).strip()]
        return "\n".join(items)
    return str(value).strip()


def _sanitize_bug_report_text(text: str) -> str:
    cleaned: list[str] = []
    skip_remaining = False
    for raw_line in str(text).splitlines():
        line = raw_line.strip()
        lowered = line.lower()
        if skip_remaining:
            continue
        if not line:
            continue
        if lowered.startswith(BUG_REPORT_NOISE_PREFIXES):
            continue
        if lowered.startswith(BUG_REPORT_SECTION_PREFIXES):
            if lowered.startswith("recent conversation"):
                skip_remaining = True
                continue
            if lowered.startswith("summary:"):
                cleaned.append(line.split(":", 1)[1].strip())
            continue
        if lowered.startswith("- user:") or lowered.startswith("- assistant:"):
            cleaned.append(line.split(":", 1)[1].strip())
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


# === General Task Triage Helpers ===

def _extract_requirements(payload: dict) -> list[dict]:
    """Extract requirements from task payload."""
    requirements = []
    
    # Look for explicit requirements
    if "requirements" in payload:
        for req in payload.get("requirements", []):
            requirements.append({"type": "explicit", "description": str(req)})
    
    # Look for acceptance criteria
    if "acceptance_criteria" in payload:
        for criteria in payload.get("acceptance_criteria", []):
            requirements.append({"type": "acceptance", "description": str(criteria)})
    
    # Look for constraints
    if "constraints" in payload:
        for constraint in payload.get("constraints", []):
            requirements.append({"type": "constraint", "description": str(constraint)})
    
    # Infer from description
    description = str(payload.get("description", ""))
    if "must " in description.lower():
        requirements.append({"type": "inferred", "description": "Functional requirements from description"})
    
    return requirements


def _assess_scope(payload: dict) -> dict:
    """Assess task scope and complexity."""
    description = str(payload.get("description", ""))
    title = str(payload.get("title", ""))
    
    # Simple heuristics
    word_count = len(description.split())
    
    scope = "small"
    if word_count > 500:
        scope = "large"
    elif word_count > 100:
        scope = "medium"
    
    # Check for complexity indicators
    complexity_keywords = ["integrate", "migrate", "refactor", "redesign", "architecture"]
    if any(kw in description.lower() for kw in complexity_keywords):
        scope = "large" if scope != "large" else scope
    
    return {
        "estimated_size": scope,
        "word_count": word_count,
        "complexity": "medium" if scope == "medium" else "low",
    }


def _compute_general_confidence(task_type: str, payload: dict, requirements: list[dict]) -> float:
    """Compute confidence for general task triage."""
    confidence = 0.5  # Base confidence
    
    # More requirements = higher confidence
    if len(requirements) >= 3:
        confidence += 0.2
    elif len(requirements) >= 1:
        confidence += 0.1
    
    # Detailed description = higher confidence
    description = str(payload.get("description", ""))
    if len(description) > 200:
        confidence += 0.15
    elif len(description) > 50:
        confidence += 0.05
    
    # Has acceptance criteria
    if payload.get("acceptance_criteria"):
        confidence += 0.15
    
    # Has examples
    if payload.get("examples"):
        confidence += 0.1
    
    return min(confidence, 0.95)


def _build_general_summary(task_type: str, payload: dict, requirements: list[dict]) -> str:
    """Build summary for general task."""
    title = payload.get("title", "Untitled task")
    req_count = len(requirements)
    
    summaries = {
        "feature_request": f"Feature request: {title}. {req_count} requirements identified.",
        "planning_task": f"Planning task: {title}. Scope analysis complete.",
        "architecture_review": f"Architecture review: {title}. System analysis ready.",
        "refactoring": f"Refactoring task: {title}. Impact assessment complete.",
        "new_project": f"New project: {title}. Scaffolding requirements identified.",
        "general_coding": f"Coding task: {title}. {req_count} requirements identified.",
    }
    
    return summaries.get(task_type, f"Task: {title}. {req_count} requirements identified.")


def _build_general_evidence_gaps(task_type: str, requirements: list[dict], workspace_gap: str) -> list[str]:
    """Build evidence gaps for general task."""
    gaps = []
    
    if len(requirements) == 0:
        gaps.append("No explicit requirements provided.")
    
    if workspace_gap:
        gaps.append(workspace_gap)
    
    # Task-type specific gaps
    if task_type == "feature_request" and not requirements:
        gaps.append("User stories or use cases not specified.")
    
    if task_type == "new_project":
        gaps.append("Tech stack preferences not specified.")
        gaps.append("Deployment target not specified.")
    
    return gaps


def _build_general_next_step(task_type: str, scope: dict, evidence_gaps: list[str]) -> str:
    """Build recommended next step for general task."""
    if evidence_gaps:
        return "Clarify requirements and evidence gaps before proceeding to planning."

    next_steps = {
        "feature_request": "Proceed to implementation planning with requirements analysis.",
        "planning_task": "Begin milestone breakdown and resource estimation.",
        "architecture_review": "Analyze system components and document trade-offs.",
        "refactoring": "Assess impact scope and create migration plan.",
        "new_project": "Create project scaffold with recommended structure.",
        "general_coding": "Begin implementation planning.",
    }

    return next_steps.get(task_type, "Begin task planning and analysis.")


# === Bug Tracing Plan Generator ===

def _generate_tracing_plan(
    normalized: dict,
    top_candidates: list[dict],
    workspace_context: dict | None,
    evidence_gaps: list[str],
) -> dict:
    """Generate explicit tracing plan for low-confidence bugs.
    
    This is REQUIRED when confidence < 75% or no related files found.
    Codey must state EXPLICITLY:
    - What files/directories he'll trace
    - In what order
    - Why each trace is relevant
    - What evidence he's looking for
    
    Args:
        normalized: Normalized bug report data
        top_candidates: Top candidate subsystems
        workspace_context: Workspace structure if available
        evidence_gaps: Missing information
        
    Returns:
        Explicit tracing plan with ordered steps
    """
    title = normalized.get("title", "")
    description = normalized.get("description", "")
    
    # Extract key symptoms from bug report
    symptoms = _extract_symptoms(title, description)
    
    # Build tracing steps based on symptoms and subsystems
    tracing_steps = []
    step_num = 0
    
    # Step 1: Start with most likely subsystem
    if top_candidates and top_candidates[0]["subsystem_id"] != "general_triage":
        step_num += 1
        candidate = top_candidates[0]
        tracing_steps.append({
            "step": step_num,
            "action": "trace_subsystem",
            "target": candidate["subsystem_id"],
            "files_to_check": _get_subsystem_files(candidate["subsystem_id"]),
            "reason": f"Most likely subsystem based on keywords: {', '.join(candidate['signals'][:3])}",
            "looking_for": f"Code paths related to {candidate['label']}",
            "expected_outcome": f"Identify specific files in {candidate['label']} that handle this functionality",
        })
    
    # Step 2: Check entry points mentioned in bug
    if symptoms.get("entry_points"):
        step_num += 1
        tracing_steps.append({
            "step": step_num,
            "action": "trace_entry_points",
            "target": symptoms["entry_points"],
            "files_to_check": [],  # Will be populated during execution
            "reason": "Bug report mentions specific entry points or user actions",
            "looking_for": "Code that handles these entry points",
            "expected_outcome": "Trace from entry point to failure location",
        })
    
    # Step 3: Check error messages or symptoms
    if symptoms.get("error_patterns"):
        step_num += 1
        tracing_steps.append({
            "step": step_num,
            "action": "search_error_patterns",
            "target": symptoms["error_patterns"],
            "files_to_check": [],
            "reason": "Search for code that generates or handles these error patterns",
            "looking_for": "Error handling code, exception throws, logging statements",
            "expected_outcome": "Locate source of errors mentioned in bug report",
        })
    
    # Step 4: Check recent changes (if available)
    step_num += 1
    tracing_steps.append({
        "step": step_num,
        "action": "check_recent_changes",
        "target": "git_log",
        "files_to_check": [],
        "reason": "Bugs often introduced in recent changes",
        "looking_for": "Recent commits that modified relevant files",
        "expected_outcome": "Identify commits that may have introduced the bug",
    })
    
    # Step 5: Check related tests
    step_num += 1
    tracing_steps.append({
        "step": step_num,
        "action": "check_related_tests",
        "target": "test_files",
        "files_to_check": [],
        "reason": "Tests document expected behavior and may reveal regressions",
        "looking_for": "Tests that cover the affected functionality",
        "expected_outcome": "Run tests to confirm bug and identify breaking changes",
    })
    
    # Step 6: Binary search / isolation
    step_num += 1
    tracing_steps.append({
        "step": step_num,
        "action": "isolate_bug",
        "target": "minimal_reproduction",
        "files_to_check": [],
        "reason": "Isolate minimal reproduction to narrow down root cause",
        "looking_for": "Minimal code path that reproduces the bug",
        "expected_outcome": "Reproducible test case that fails consistently",
    })
    
    return {
        "confidence_level": "low",
        "requires_investigation": True,
        "total_steps": len(tracing_steps),
        "steps": tracing_steps,
        "summary": f"Systematic investigation plan with {len(tracing_steps)} steps to locate root cause",
    }


def _extract_symptoms(title: str, description: str) -> dict:
    """Extract symptoms from bug report for tracing."""
    text = f"{title} {description}".lower()
    
    symptoms = {
        "entry_points": [],
        "error_patterns": [],
        "components": [],
    }
    
    # Look for entry points (user actions, API calls, etc.)
    entry_keywords = ["when i", "clicking", "opening", "loading", "navigating", "calling"]
    for keyword in entry_keywords:
        if keyword in text:
            symptoms["entry_points"].append(keyword)
    
    # Look for error patterns
    error_keywords = ["crash", "error", "failed", "exception", "traceback", "null", "undefined"]
    for keyword in error_keywords:
        if keyword in text:
            symptoms["error_patterns"].append(keyword)
    
    # Look for components
    component_keywords = ["keyboard", "voice", "navigation", "authentication", "database", "api", "offline"]
    for keyword in component_keywords:
        if keyword in text:
            symptoms["components"].append(keyword)
    
    return symptoms


def _get_subsystem_files(subsystem_id: str) -> list[str]:
    """Get typical files for a subsystem (for tracing guidance)."""
    subsystem_files = {
        "local_llm_runtime": ["llm.py", "runtime.py", "ollama.py", "provider.py"],
        "bug_reporting": ["bug_report*.py", "triage*.py"],
        "orty_integration": ["orty*.py", "integration*.py"],
        "memory": ["memory*.py"],
        "sandbox": ["sandbox*.py", "docker*.py"],
        "api": ["api*.py", "routes*.py"],
        "general_triage": [],
    }
    return subsystem_files.get(subsystem_id, [])


def _path_is_noise(path: str) -> bool:
    lowered = path.lower().replace("\\", "/")
    parts = [part for part in lowered.split("/") if part]
    return any(part in NOISE_PATH_SEGMENTS for part in parts)


def _is_code_candidate(path: str) -> bool:
    lowered = path.lower().replace("\\", "/")
    return lowered.endswith((".kt", ".java", ".py", ".cpp", ".c", ".h", ".ts", ".tsx", ".js", ".jsx"))


def _path_priority(path: str) -> int:
    lowered = path.lower().replace("\\", "/")
    if "/src/main/" in lowered:
        return 0
    if "/src/test/" in lowered or lowered.startswith("tests/"):
        return 1
    if lowered.endswith((".kt", ".java", ".py", ".cpp", ".c", ".ts", ".tsx", ".js")):
        return 2
    return 5


def _environment_has_signal(environment: dict) -> bool:
    return any(str(value).strip() for value in environment.values())


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            result.append(value)
            seen.add(value)
    return result


def _now_ms() -> int:
    return int(time.time() * 1000)
