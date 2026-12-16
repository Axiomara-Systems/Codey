"""Verification test execution.

Slice 7: Run tests, lint, and custom verification commands.
"""

from dataclasses import dataclass
from pathlib import Path
import subprocess
import tempfile
import shutil


@dataclass(frozen=True)
class VerificationResult:
    """Result of a verification run."""
    passed: bool
    command_type: str  # "test", "lint", "custom"
    command: str
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float
    
    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "command_type": self.command_type,
            "command": self.command,
            "exit_code": self.exit_code,
            "stdout": self.stdout[:500] if self.stdout else "",
            "stderr": self.stderr[:500] if self.stderr else "",
            "duration_seconds": self.duration_seconds,
        }


class VerificationRunner:
    """Runs verification commands in sandbox.
    
    Slice 7: Executes tests, lint, and custom verification commands.
    """
    
    def __init__(
        self,
        workspace_path: str | Path,
        timeout_seconds: int = 300,
    ):
        self.workspace_path = Path(workspace_path).resolve()
        self.timeout_seconds = timeout_seconds
    
    def run_verification(
        self,
        command_type: str,
        command: str,
        cwd: str | None = None,
    ) -> VerificationResult:
        """Run a verification command.
        
        Args:
            command_type: Type of verification ("test", "lint", "custom")
            command: Command to execute
            cwd: Working directory (relative to workspace)
            
        Returns:
            VerificationResult
        """
        import time
        start_time = time.time()
        
        # Determine working directory
        if cwd:
            work_dir = self.workspace_path / cwd
        else:
            work_dir = self.workspace_path
        
        # Run command
        try:
            result = subprocess.run(
                command,
                shell=True,
                cwd=work_dir,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
            
            duration = time.time() - start_time
            
            # Determine if passed based on command type
            passed = self._determine_pass(command_type, result.returncode, result.stdout)
            
            return VerificationResult(
                passed=passed,
                command_type=command_type,
                command=command,
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
                duration_seconds=duration,
            )
        
        except subprocess.TimeoutExpired:
            duration = time.time() - start_time
            return VerificationResult(
                passed=False,
                command_type=command_type,
                command=command,
                exit_code=-1,
                stdout="",
                stderr=f"Command timed out after {self.timeout_seconds}s",
                duration_seconds=duration,
            )
        
        except Exception as e:
            duration = time.time() - start_time
            return VerificationResult(
                passed=False,
                command_type=command_type,
                command=command,
                exit_code=-1,
                stdout="",
                stderr=str(e),
                duration_seconds=duration,
            )
    
    def _determine_pass(
        self,
        command_type: str,
        exit_code: int,
        stdout: str,
    ) -> bool:
        """Determine if verification passed.
        
        Args:
            command_type: Type of verification
            exit_code: Command exit code
            stdout: Command stdout
            
        Returns:
            True if passed
        """
        if command_type == "test":
            # Tests pass with exit code 0
            return exit_code == 0
        
        elif command_type == "lint":
            # Lint passes with exit code 0
            return exit_code == 0
        
        elif command_type == "custom":
            # Custom commands - check for success indicators
            if exit_code != 0:
                return False
            
            # Check stdout for failure indicators
            failure_indicators = ["FAILED", "ERROR", "FAIL"]
            for indicator in failure_indicators:
                if indicator in stdout.upper():
                    return False
            
            return True
        
        return exit_code == 0
    
    def run_tests(
        self,
        test_command: str = "pytest -q",
        test_dir: str | None = None,
    ) -> VerificationResult:
        """Run test suite.
        
        Args:
            test_command: Test command to run
            test_dir: Test directory (relative to workspace)
            
        Returns:
            VerificationResult
        """
        return self.run_verification(
            command_type="test",
            command=test_command,
            cwd=test_dir,
        )
    
    def run_lint(
        self,
        lint_command: str = "flake8 .",
    ) -> VerificationResult:
        """Run linter.
        
        Args:
            lint_command: Lint command to run
            
        Returns:
            VerificationResult
        """
        return self.run_verification(
            command_type="lint",
            command=lint_command,
        )
    
    def run_custom(
        self,
        command: str,
        cwd: str | None = None,
    ) -> VerificationResult:
        """Run custom verification command.
        
        Args:
            command: Command to run
            cwd: Working directory
            
        Returns:
            VerificationResult
        """
        return self.run_verification(
            command_type="custom",
            command=command,
            cwd=cwd,
        )
