# Bug-Fighting Capabilities - Sliced Project Plan

## Overview

Codey needs 7 critical capabilities to seriously tackle bugs. These are sliced into **8 bite-sized pieces** (Slices 10-17) with appropriate reporting and gating.

## Slices Summary

| Slice | Capability | Tests | Gate |
|-------|------------|-------|------|
| 10 | Code Tracing P1 (Call Graph) | 164+ | Symbol + call graph working |
| 11 | Code Tracing P2 (Data Flow) | 184+ | Full execution path tracing |
| 12 | Evidence Collector | 204+ | **Checkpoint 5** - P0 complete |
| 13 | Test Runner | 224+ | Can run tests in sandbox |
| 14 | Context Manager (1M+ lines) | 244+ | Can handle large codebases |
| 15 | Root Cause Analyzer | 264+ | Can prove root cause |
| 16 | Enhanced Workspace | 284+ | Deep code understanding |
| 17 | Progress Tracker | 294+ | Visible progress tracking |

## Detailed Slices

### Slice 10: Code Tracing Engine - Part 1 (Call Graph)

**Goal:** Enable Codey to trace what-calls-what across the entire codebase.

**Build:**
- Create `src/cody/tracing/` module
- `symbol_resolver.py` - cross-file symbol resolution (tree-sitter)
- `call_graph.py` - build call graphs from entry points
- 20+ new tests

**Gate:**
- Symbol resolver finds function definitions in multi-file projects ✓
- Symbol resolver finds all 10+ references to a symbol ✓
- Call graph builder traces 5+ levels deep ✓
- Call graph shows all callers and callees ✓
- Test suite: 164+ tests (20 new) ✓
- Documentation: `docs/CODE_TRACING.md` ✓

**Reporting:**
- End of session: Update "Current Snapshot" with slice progress
- End of slice: Add to "Progress Log" with test count

---

### Slice 11: Code Tracing Engine - Part 2 (Data Flow)

**Goal:** Enable Codey to trace data flow through the codebase.

**Build:**
- `data_flow.py` - track variables through code
- `tracer.py` - main tracing engine (integrates all components)
- 20+ new tests

**Gate:**
- Data flow tracer tracks variable through 3+ function calls ✓
- Tracing engine builds complete execution path ✓
- Can trace from API endpoint to database query ✓
- Test suite: 184+ tests (20 new) ✓
- Demo: Trace a real bug from entry to failure location ✓

**Reporting:**
- End of session: Update "Current Snapshot"
- End of slice: Add to "Progress Log"

---

### Slice 12: Evidence Collector **[CHECKPOINT 5]**

**Goal:** Enable Codey to automatically gather proof of root cause.

**Build:**
- Create `src/cody/evidence/` module
- `collector.py` - evidence collector
- `git_evidence.py` - git log analyzer
- `test_evidence.py` - test result collector
- `graph.py` - evidence graph
- 20+ new tests

**Gate:**
- Evidence collector finds all 5+ code paths for a symptom ✓
- Git evidence finds introducing commit ✓
- Test evidence runs 3+ related tests ✓
- Evidence graph connects all evidence ✓
- Test suite: 204+ tests (20 new) ✓
- Demo: Gather evidence for a real bug ✓

**⚠️ CHECKPOINT 5: P0 Capabilities Complete**
- Operator review REQUIRED before advancing
- Demo: Trace a real bug from entry to root cause
- Demo: Gather evidence automatically
- **Decision:** Continue to P1 capabilities or stop/pivot

---

### Slice 13: Test Runner Integration

**Goal:** Enable Codey to run tests in sandbox to confirm bugs and verify fixes.

**Build:**
- Create `src/cody/testing/` module
- `runner.py` - test runner with Docker sandbox
- `discovery.py` - test discovery
- `reproduction.py` - reproduction generator
- 20+ new tests

**Gate:**
- Test runner discovers 10+ tests in a project ✓
- Test runner executes tests in Docker sandbox ✓
- Reproduction generator creates failing test for bug ✓
- Test suite: 224+ tests (20 new) ✓
- Demo: Confirm a real bug with failing test ✓

**Reporting:**
- End of session: Update "Current Snapshot"
- End of slice: Add to "Progress Log"

---

### Slice 14: Context Manager (1M+ Lines)

**Goal:** Enable Codey to handle 1M+ line codebases efficiently.

**Build:**
- Create `src/cody/context/` module
- `manager.py` - context manager
- `indexer.py` - code indexer
- `retriever.py` - relevant context retriever (RAG)
- `summarizer.py` - context summarizer
- 20+ new tests

**Gate:**
- Can index 100K+ line codebase ✓
- Can retrieve relevant context for query ✓
- Can summarize 50+ files into key points ✓
- Test suite: 244+ tests (20 new) ✓
- Demo: Analyze 1M line codebase ✓

**Reporting:**
- End of session: Update "Current Snapshot"
- End of slice: Add to "Progress Log"

---

### Slice 15: Root Cause Analyzer

**Goal:** Enable Codey to prove root cause with evidence.

**Build:**
- Create `src/cody/analysis/` module
- `root_cause.py` - root cause analyzer
- `ranking.py` - cause ranking
- `proof.py` - proof builder
- 20+ new tests

**Gate:**
- Analyzer identifies correct root cause from evidence ✓
- Ranking puts correct cause in top 3 ✓
- Proof builder creates evidence chain ✓
- Test suite: 264+ tests (20 new) ✓
- Demo: Prove root cause for real bug with evidence ✓

**Reporting:**
- End of session: Update "Current Snapshot"
- End of slice: Add to "Progress Log"

---

### Slice 16: Enhanced Workspace Inspector

**Goal:** Enable Codey to deeply understand codebases.

**Build:**
- Enhance `src/cody/workspace/` module
- `dependencies.py` - dependency analyzer
- `architecture.py` - architecture analyzer
- 20+ new tests

**Gate:**
- Dependency analyzer builds graph for 50+ file project ✓
- Architecture analyzer documents system structure ✓
- Test suite: 284+ tests (20 new) ✓
- Demo: Analyze architecture of real project ✓

**Reporting:**
- End of session: Update "Current Snapshot"
- End of slice: Add to "Progress Log"

---

### Slice 17: Progress Tracker

**Goal:** Provide visible progress tracking for tracing.

**Build:**
- Create `src/cody/progress/` module
- `tracker.py` - progress tracker
- 10+ new tests

**Gate:**
- Progress tracker shows 20/50 steps (40%) ✓
- ETA estimation within 20% accuracy ✓
- Test suite: 294+ tests (10 new) ✓
- Demo: Show progress for ongoing tracing ✓

**Reporting:**
- End of session: Update "Current Snapshot"
- End of slice: Add to "Progress Log"

---

## Reporting Rules

### Session Update Rule

At the end of **each work session**, update ONLY these fields in Projectplan.md:

```markdown
### Current Snapshot
- Bookmark date: [today's date]
- Current slice: Slice N
- Slice status: Green/Yellow/Red
- Last green slice: Slice N
- Active blockers: [any new blockers]
- Next resume action: [clear next steps]
```

### Progress Log Rule

At the end of **each slice**, add to Progress Log:

```markdown
- YYYY-MM-DD: Slice N completed on `branch-name`; [description of what was built]. Test suite grew to N passing tests.
```

### Gate Rule

**NEVER advance to next slice until current slice gate is GREEN:**

```
Slice N Gate:
□ All criteria met
□ Tests passing
□ Demo working
□ Documentation written

Status: GREEN ✓ / YELLOW ⚠️ / RED ✗
```

---

## Checkpoint Schedule

| Checkpoint | After Slice | Decision |
|------------|-------------|----------|
| 1 | Slice 3 | Continue from task API to repo-attached work? |
| 2 | Slice 5 | Continue from read-only to write-capable? |
| 3 | Slice 7 | Allow Orty integration? |
| 4 | Slice 9 | Beta release go/no-go? |
| **5** | **Slice 12** | **Continue to P1 capabilities or stop/pivot?** |
| 6 | Slice 14 | Production readiness? |

---

## File Structure

```
/home/ortluk/ortluk-hub/Codey/src/cody/
├── tracing/           # Slice 10-11
│   ├── __init__.py
│   ├── symbol_resolver.py
│   ├── call_graph.py
│   ├── data_flow.py
│   └── tracer.py
│
├── evidence/          # Slice 12
│   ├── __init__.py
│   ├── collector.py
│   ├── git_evidence.py
│   ├── test_evidence.py
│   └── graph.py
│
├── testing/           # Slice 13
│   ├── __init__.py
│   ├── runner.py
│   ├── discovery.py
│   └── reproduction.py
│
├── context/           # Slice 14
│   ├── __init__.py
│   ├── manager.py
│   ├── indexer.py
│   ├── retriever.py
│   └── summarizer.py
│
├── analysis/          # Slice 15
│   ├── __init__.py
│   ├── root_cause.py
│   ├── ranking.py
│   └── proof.py
│
├── workspace/         # Slice 16
│   ├── __init__.py
│   ├── dependencies.py
│   └── architecture.py
│
└── progress/          # Slice 17
    ├── __init__.py
    └── tracker.py
```

---

## Summary

**8 slices, 7 capabilities, 150+ new tests, 4-6 weeks of work:**

```
┌────────────────────────────────────────────────┐
│  SLICED PLAN: BUG-FIGHTING CAPABILITIES        │
├────────────────────────────────────────────────┤
│  Slice 10:  Call Graph         [164 tests]     │
│  Slice 11:  Data Flow          [184 tests]     │
│  Slice 12:  Evidence           [204 tests] ← CP5
│  Slice 13:  Test Runner        [224 tests]     │
│  Slice 14:  Context Mgr        [244 tests]     │
│  Slice 15:  Root Cause         [264 tests]     │
│  Slice 16:  Workspace          [284 tests]     │
│  Slice 17:  Progress           [294 tests]     │
└────────────────────────────────────────────────┘
```

**Each slice is bite-sized, testable, and has clear gates.**

**NO advancing without green gates!**
