# Orty-Codey Integration Guide

This guide shows how to integrate Orty's bug report backlog with Codey for automatic processing.

## Installation

In Orty's environment, install Codey as a dependency:

```bash
pip install -e /path/to/Codey
```

Or add to Orty's requirements:

```
codey @ git+https://github.com/ortluk/Codey.git@main
```

## Quick Start

### 1. Scan Bug Reports from Orty's Memory

```python
from cody.orty_integration import BugReportScanner, BugReport

# Get bug reports from Orty's memory tables
bug_table = orty.memory.get_bug_reports()  # Orty's internal API

scanner = BugReportScanner()
bug_reports = scanner.scan_from_table(bug_table)

print(f"Scanned {len(bug_reports)} bug reports")
```

### 2. Submit to Codey and Auto-Process

```python
from cody.orty_integration import (
    BacklogProcessor,
    AutoApprovalConfig,
)

# Configure auto-approval rules
auto_config = AutoApprovalConfig(
    auto_approve_confidence_threshold=0.75,  # Auto-approve if 75%+ confident
    auto_approve_max_risk="low",              # Only low-risk changes
    auto_approve_max_complexity="small",      # Small complexity max
    auto_approve_products=["alfred"],         # Only auto-approve Alfred bugs
)

# Create processor
processor = BacklogProcessor(
    codey_url="http://codey:8000",           # Codey API URL
    api_key="orty-service-key",              # Optional auth
    auto_approval_config=auto_config,
    workspace_ref="/path/to/Alfred",         # Code workspace
)

# Process entire backlog
summary = processor.process_backlog(
    bug_reports=bug_reports,
    auto_approve=True,
)

print(f"Processed {summary.total_bugs} bugs")
print(f"  Successful: {summary.successful}")
print(f"  Auto-approved: {summary.auto_approved}")
print(f"  Completed: {summary.completed}")
print(f"  Manual review required: {summary.manual_review_required}")
```

### 3. Track Individual Bug Progress

```python
from cody.orty_integration import CodeyTaskManager

task_manager = CodeyTaskManager(
    codey_url="http://codey:8000",
    bot_id="orty-supervisor",
)

# Submit single bug
response = task_manager.submit_bug(bug_report)
task_id = response.task["task_id"]

# Track with event callbacks
def on_event(event, task_id):
    print(f"Event: {event['event_type']} - {event['message']}")
    orty.notify_user(f"Bug {bug_report.bug_id}: {event['message']}")

task_manager.register_handler("TASK_TRIAGED", on_event)
task_manager.register_handler("PLAN_CREATED", on_event)
task_manager.register_handler("PLAN_APPROVED", on_event)
task_manager.register_handler("VERIFICATION_PASSED", on_event)

# Track to completion
final_state = task_manager.track_task(task_id, emit_event=on_event)
print(f"Final state: {final_state['status']}")
```

## Integration with Orty's Bot Supervisory Code

### Add to Orty's Task Assignment System

```python
# In Orty's bot_supervisor.py or equivalent

from cody.orty_integration import BacklogProcessor, AutoApprovalConfig

class OrtyBotSupervisor:
    def __init__(self):
        self.codey_processor = BacklogProcessor(
            codey_url=os.getenv("CODEY_URL", "http://codey:8000"),
            api_key=os.getenv("CODEY_API_KEY"),
            auto_approval_config=AutoApprovalConfig(
                auto_approve_confidence_threshold=0.80,
                auto_approve_max_risk="low",
                auto_approve_products=["alfred", "orty"],
            ),
            workspace_ref=os.getenv("ALFRED_WORKSPACE"),
        )
    
    async def process_bug_backlog(self):
        """Process pending bug reports from memory."""
        # Get bugs from Orty's memory tables
        bug_table = self.memory.get_table("bug_reports")
        
        # Filter to pending bugs
        pending_bugs = [
            b for b in bug_table 
            if b.get("status") in ("new", "triaged", "waiting_codey")
        ]
        
        # Scan and convert to BugReport objects
        scanner = BugReportScanner()
        bug_reports = scanner.scan_from_table(pending_bugs)
        
        # Submit to Codey
        summary = self.codey_processor.process_backlog(
            bug_reports=bug_reports,
            auto_approve=True,
        )
        
        # Update Orty's bug tracking
        for result in summary.results:
            if result.success:
                self.memory.update_bug(
                    bug_id=result.bug_id,
                    status="in_codey_processing",
                    codey_task_id=result.codey_task_id,
                )
                
                if result.was_auto_approved:
                    self.notify_user(
                        f"Bug {result.bug_id} auto-approved for fix",
                        priority="info",
                    )
        
        return summary
    
    async def on_codey_task_event(self, event: dict):
        """Handle events from Codey tasks."""
        task_id = event.get("task_id")
        event_type = event.get("event_type")
        
        # Find corresponding bug
        bug_id = self.memory.get_bug_for_codey_task(task_id)
        
        if event_type == "VERIFICATION_PASSED":
            self.memory.update_bug(
                bug_id=bug_id,
                status="fixed",
                fixed_at=int(time.time() * 1000),
            )
            self.notify_user(f"Bug {bug_id} has been fixed and verified!")
        
        elif event_type == "VERIFICATION_FAILED":
            self.memory.update_bug(
                bug_id=bug_id,
                status="fix_failed",
            )
            self.notify_user(
                f"Bug {bug_id} fix verification failed, needs review",
                priority="warning",
            )
```

## Configuration Options

### Auto-Approval Rules

```python
AutoApprovalConfig(
    # Confidence threshold (0.0 to 1.0)
    auto_approve_confidence_threshold=0.75,
    
    # Max risk level: "low", "medium", "high"
    auto_approve_max_risk="low",
    
    # Max complexity: "trivial", "small", "medium", "large"
    auto_approve_max_complexity="small",
    
    # Only auto-approve these products
    auto_approve_products=["alfred"],
    
    # Never auto-approve these products
    never_auto_approve_products=["critical-system"],
    
    # Custom approval function (overrides other rules)
    custom_approval_fn=lambda plan, bug: (True, "custom reason"),
)
```

### Environment Variables

```bash
# Codey API configuration
CODEY_URL=http://codey:8000
CODEY_API_KEY=orty-service-key

# Workspace configuration
ALFRED_WORKSPACE=/path/to/Alfred
ORTY_WORKSPACE=/path/to/Orty

# Auto-approval configuration
CODEY_AUTO_APPROVE_THRESHOLD=0.75
CODEY_AUTO_APPROVE_MAX_RISK=low
CODEY_AUTO_APPROVE_PRODUCTS=alfred,orty
```

## Error Handling

```python
from cody.orty_integration import BacklogProcessor

processor = BacklogProcessor(codey_url="http://codey:8000")

try:
    summary = processor.process_backlog(bug_reports)
    
    # Check for failures
    if summary.failed > 0:
        for result in summary.results:
            if not result.success:
                logger.error(
                    f"Bug {result.bug_id} failed: {result.error}"
                )
                # Retry logic or manual escalation
                
except ConnectionError as e:
    logger.error(f"Codey unavailable: {e}")
    # Queue bugs for later processing
    
except Exception as e:
    logger.exception(f"Backlog processing failed: {e}")
```

## Monitoring and Observability

```python
# Log processing summary
logger.info(f"""
Backlog Processing Complete:
  Total: {summary.total_bugs}
  Successful: {summary.successful}
  Failed: {summary.failed}
  Auto-approved: {summary.auto_approved}
  Completed: {summary.completed}
  In Progress: {summary.in_progress}
  Processing Time: {summary.processing_time_ms}ms
""")

# Track individual results
for result in summary.results:
    if result.was_auto_approved:
        metrics.increment("codey.auto_approved")
    if result.codey_task_status == "completed":
        metrics.increment("codey.completed")
    if result.error:
        metrics.increment("codey.failed")
```

## API Reference

### BugReport

```python
BugReport(
    bug_id: str,                    # Unique bug identifier
    title: str,                     # Bug title
    description: str,               # Full description
    source_product: str,            # e.g., "alfred", "orty"
    priority: BugPriority,          # CRITICAL, HIGH, NORMAL, LOW
    status: BugStatus,              # NEW, TRIAGED, IN_PROGRESS, etc.
    reported_at: int,               # Unix timestamp (ms)
    conversation_id: str,           # Orty conversation ID
    logs: str,                      # Log excerpts
    reproduction_notes: str,        # Steps to reproduce
    expected_behavior: str,         # What should happen
    actual_behavior: str,           # What actually happened
    build_version: str,             # App version
    environment: dict,              # Environment details
    attachments: list[str],         # File attachments
    metadata: dict,                 # Additional data
)
```

### BacklogSummary

```python
BacklogSummary(
    total_bugs: int,
    successful: int,
    failed: int,
    auto_approved: int,
    manual_review_required: int,
    completed: int,
    in_progress: int,
    queued: int,
    results: list[ProcessingResult],
    processing_time_ms: int,
)
```

## Next Steps

1. **Add to Orty's startup**: Initialize `BacklogProcessor` when Orty starts
2. **Schedule periodic processing**: Run backlog processor every N minutes
3. **Add user notifications**: Notify users when their bugs are fixed
4. **Monitor success rates**: Track auto-approval accuracy and adjust thresholds
