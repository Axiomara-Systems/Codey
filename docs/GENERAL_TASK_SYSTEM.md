# Codey General Task System

## Overview

Codey is not just a bug fixer - he's the **general-purpose coding agent** for the entire Orty ecosystem. You can task him with any coding work via Orty's conversational interface.

## Supported Task Types

### Feature Development
| Task Type | Description | Example |
|-----------|-------------|---------|
| `feature_request` | New feature request | "Add user authentication" |
| `feature_implementation` | Implement a feature | "Implement OAuth login" |

### Planning & Architecture
| Task Type | Description | Example |
|-----------|-------------|---------|
| `planning_task` | Plan implementation | "Plan the auth feature" |
| `architecture_review` | Review system design | "Review API architecture" |
| `design_doc` | Create design doc | "Design caching layer" |

### Code Quality
| Task Type | Description | Example |
|-----------|-------------|---------|
| `code_review` | Review existing code | "Review auth module" |
| `refactoring` | Refactor code | "Clean up API routes" |
| `tech_debt` | Address tech debt | "Fix circular imports" |

### Testing
| Task Type | Description | Example |
|-----------|-------------|---------|
| `test_writing` | Write tests | "Add unit tests for auth" |
| `test_coverage` | Improve coverage | "Increase test coverage" |

### Documentation
| Task Type | Description | Example |
|-----------|-------------|---------|
| `documentation` | Write docs | "Document API endpoints" |

### New Projects
| Task Type | Description | Example |
|-----------|-------------|---------|
| `new_project` | Create new project | "Create metrics service" |
| `project_scaffold` | Scaffold project | "Scaffold REST API" |

### General
| Task Type | Description | Example |
|-----------|-------------|---------|
| `general_coding` | General coding task | "Add logging" |
| `research_task` | Research task | "Research caching solutions" |
| `implementation_plan` | Implementation plan | "Plan migration strategy" |

## Conversation Examples

### Feature Planning

**User:** "I want to add user authentication to Alfred. Can you task Codey with planning this?"

**Orty:** [calls `submit_task(type="planning_task", ...)`]

```
I've created a planning task for Codey:

Task: plan-auth-001
Title: "Plan user authentication for Alfred"
Type: planning_task
Workspace: alfred

Codey will analyze requirements and create an implementation plan.
```

**Codey's Output:**
```
## Authentication Implementation Plan

### Requirements
1. User registration with email/password
2. Login/logout functionality
3. Session management
4. Password reset flow

### Architecture
- Use OAuth 2.0 for third-party auth
- JWT tokens for session management
- Secure password hashing (bcrypt)

### Milestones
1. Design database schema (2 days)
2. Implement auth API (3 days)
3. Add UI components (2 days)
4. Testing (1 day)

### Risks
- Token expiration handling
- Password recovery flow
```

### Refactoring Task

**User:** "The API routes need cleanup. Task Codey with refactoring them."

**Orty:** [calls `submit_task(type="refactoring", ...)`]

```
I've tasked Codey with refactoring the API routes.

Task: refactor-api-001
Type: refactoring
Workspace: orty

Codey will analyze the codebase and propose a refactoring plan.
```

### New Project

**User:** "Let's create a metrics service. Scaffold it with FastAPI."

**Orty:** [calls `submit_task(type="new_project", ...)`]

```
I've tasked Codey with creating a new metrics service.

Task: metrics-service-001
Type: new_project
Workspace: new:metrics-service

Codey will scaffold the project structure.
```

**Codey's Output:**
```
## New Project Scaffolded

Created: /home/codey/workspaces/metrics-service/

Structure:
├── src/
│   ├── main.py
│   ├── routes/
│   ├── models/
│   └── services/
├── tests/
├── requirements.txt
└── README.md

Tech Stack:
- FastAPI for API
- SQLAlchemy for ORM
- PostgreSQL for database
- pytest for testing

Ready for implementation!
```

## API Reference

### Submit General Task

```bash
POST /v1/tasks/submit
  ?task_type=planning_task
  &title=Plan%20user%20authentication
  &description=Create%20a%20plan...
  &workspace_ref=alfred
  &requirements[]=Must%20support%20OAuth
  &acceptance_criteria[]=Login%20works
```

### Submit Bug (existing)

```bash
POST /v1/bugs/submit
  ?title=Keyboard%20spacing
  &summary=Too%20much%20space
  &details=...
```

### List All Tasks

```bash
GET /v1/tasks/list
  ?type=planning_task
  ?status=triaged
```

## Task Workflow

```
1. User discusses feature with Orty
   ↓
2. Orty creates task via submit_task()
   ↓
3. Codey receives task
   ↓
4. Codey triages (analyzes requirements)
   ↓
5. Codey creates plan/design
   ↓
6. Orty reviews (auto-approve or user approval)
   ↓
7. Codey executes (if approved)
   ↓
8. Codey verifies
   ↓
9. Complete!
```

## Task Payload Structure

```json
{
  "task_type": "feature_request",
  "title": "Add user authentication",
  "description": "Implement OAuth 2.0 authentication...",
  "workspace_ref": "alfred",
  "task_payload": {
    "requirements": [
      "Must support Google OAuth",
      "Must support email/password",
      "Session timeout: 30 days"
    ],
    "acceptance_criteria": [
      "User can register",
      "User can login",
      "User can logout"
    ],
    "constraints": [
      "Use existing database",
      "No external dependencies"
    ]
  }
}
```

## Best Practices

### 1. Be Specific with Requirements
```
❌ "Add auth"
✅ "Add OAuth 2.0 authentication with Google provider, email/password fallback, 30-day sessions"
```

### 2. Include Acceptance Criteria
```
❌ "Make it work"
✅ "User can register, login, logout, and reset password"
```

### 3. Specify Constraints
```
❌ (no constraints)
✅ "Must use existing PostgreSQL database, no new services"
```

### 4. Choose Right Task Type
- Planning first → `planning_task`
- Ready to implement → `feature_implementation`
- Just exploring → `research_task`
- New repo → `new_project`

## Integration with Bug System

Tasks and bugs share the same storage, but tasks have:
- `task_type` in metadata
- Different workflow (planning → implementation)
- More flexible requirements

You can still use all the conversational commands:
- "Show me all tasks"
- "What's the status of task plan-auth-001?"
- "Approve the auth plan"

## Example: Full Feature Discussion

```
User: I want to add a caching layer to Orty

Orty: Great idea! What should we cache?

User: Query results from the database. Hit frequency is high.

Orty: [asks clarifying questions]
Orty: Should I task Codey with planning this?

User: Yes

Orty: [calls submit_task(type="planning_task", ...)]
Orty: Done! Codey will analyze and create a caching plan.

--- Codey's Analysis ---
Codey: ## Caching Strategy

### Recommendations
- Redis for distributed caching
- TTL: 5 minutes for queries
- Cache invalidation on writes

### Implementation Plan
1. Add Redis dependency
2. Create cache wrapper
3. Instrument queries
4. Add monitoring

User: Looks good, approve it

Orty: [calls approve_task_plan()]
Orty: ✅ Approved! Codey is implementing...
```

## Future Enhancements

1. **Task templates** - Pre-defined task structures
2. **Dependency tracking** - Link related tasks
3. **Milestone tracking** - Break into subtasks
4. **Time estimation** - Auto-estimate effort
5. **Resource allocation** - Assign to specific repos
