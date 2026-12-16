"""Sandbox test runner using Docker."""

from dataclasses import dataclass, field
from pathlib import Path
import subprocess
import tempfile
import shutil
from typing import Optional


@dataclass
class TestResult:
    """Result of a test execution."""
    test_name: str
    status: str  # "passed", "failed", "error", "skipped"
    duration: float
    output: str
    error_message: str = ""
    test_file: str = ""
    
    def to_dict(self) -> dict:
        return {
            "test_name": self.test_name,
            "status": self.status,
            "duration": self.duration,
            "output": self.output[:500] if self.output else "",
            "error_message": self.error_message[:500] if self.error_message else "",
            "test_file": self.test_file,
        }


class SandboxTestRunner:
    """Runs tests in a Docker sandbox for isolation.
    
    Usage:
        runner = SandboxTestRunner("/path/to/workspace")
        results = runner.run_tests(["test_file.py"])
    """
    
    def __init__(
        self,
        workspace_path: str | Path,
        docker_image: str = "python:3.12-slim",
        timeout: int = 300,
    ):
        self.workspace_path = Path(workspace_path).resolve()
        self.docker_image = docker_image
        self.timeout = timeout
        self._check_docker()
    
    def _check_docker(self) -> None:
        """Check if Docker is available."""
        try:
            result = subprocess.run(
                ["docker", "--version"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                raise RuntimeError("Docker not available")
        except FileNotFoundError:
            raise RuntimeError("Docker not installed")
        except subprocess.TimeoutExpired:
            raise RuntimeError("Docker check timed out")
    
    def run_tests(
        self,
        test_paths: list[str],
        requirements: list[str] | None = None,
        setup_commands: list[str] | None = None,
    ) -> list[TestResult]:
        """Run tests in Docker sandbox.
        
        Args:
            test_paths: Paths to test files
            requirements: pip requirements to install
            setup_commands: Setup commands to run before tests
            
        Returns:
            List of TestResult objects
        """
        # Create temporary directory for test execution
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Copy workspace to temp directory
            test_workspace = tmpdir / "workspace"
            shutil.copytree(self.workspace_path, test_workspace)
            
            # Create Dockerfile
            dockerfile = self._create_dockerfile(
                test_workspace,
                requirements or [],
                setup_commands or [],
            )
            
            # Build Docker image
            image_tag = self._build_image(test_workspace, dockerfile)
            
            # Run tests
            results = self._run_tests_in_container(
                image_tag,
                test_paths,
                test_workspace,
            )
            
            return results
    
    def _create_dockerfile(
        self,
        workspace: Path,
        requirements: list[str],
        setup_commands: list[str],
    ) -> Path:
        """Create Dockerfile for test execution."""
        dockerfile = workspace / "Dockerfile.test"
        
        content = f"""FROM {self.docker_image}

WORKDIR /workspace

# Install dependencies
RUN pip install --no-cache-dir pytest

# Install custom requirements
"""
        for req in requirements:
            content += f"RUN pip install --no-cache-dir {req}\n"
        
        # Add setup commands
        for cmd in setup_commands:
            content += f"RUN {cmd}\n"
        
        # Copy workspace
        content += """
COPY . /workspace/

# Run tests
CMD ["pytest", "-v", "--tb=short"]
"""
        
        dockerfile.write_text(content)
        return dockerfile
    
    def _build_image(self, workspace: Path, dockerfile: Path) -> str:
        """Build Docker image."""
        image_tag = f"codey-test-{workspace.name}"
        
        result = subprocess.run(
            ["docker", "build", "-t", image_tag, "-f", str(dockerfile), str(workspace)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        
        if result.returncode != 0:
            raise RuntimeError(f"Docker build failed: {result.stderr}")
        
        return image_tag
    
    def _run_tests_in_container(
        self,
        image_tag: str,
        test_paths: list[str],
        workspace: Path,
    ) -> list[TestResult]:
        """Run tests in Docker container."""
        results = []
        
        for test_path in test_paths:
            # Run pytest on the test file
            cmd = [
                "docker", "run", "--rm",
                "-v", f"{workspace}:/workspace",
                image_tag,
                "pytest", "-v", "--tb=short",
                f"/workspace/{test_path}",
            ]
            
            try:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
                
                # Parse pytest output
                parsed = self._parse_pytest_output(result.stdout, result.stderr, test_path)
                results.extend(parsed)
                
            except subprocess.TimeoutExpired:
                results.append(TestResult(
                    test_name=test_path,
                    status="error",
                    duration=float(self.timeout),
                    output="",
                    error_message=f"Test timed out after {self.timeout} seconds",
                    test_file=test_path,
                ))
        
        return results
    
    def _parse_pytest_output(
        self,
        stdout: str,
        stderr: str,
        test_file: str,
    ) -> list[TestResult]:
        """Parse pytest output into TestResult objects."""
        results = []
        
        # Parse test results from stdout
        for line in stdout.split("\n"):
            if "PASSED" in line or "FAILED" in line or "ERROR" in line or "SKIPPED" in line:
                parts = line.split()
                if len(parts) >= 2:
                    test_name = parts[0].replace("::", ".")
                    
                    status = "passed"
                    if "FAILED" in line:
                        status = "failed"
                    elif "ERROR" in line:
                        status = "error"
                    elif "SKIPPED" in line:
                        status = "skipped"
                    
                    results.append(TestResult(
                        test_name=test_name,
                        status=status,
                        duration=0.0,  # Would need --duration flag
                        output=line,
                        test_file=test_file,
                    ))
        
        # If no results parsed, check for errors
        if not results and stderr:
            results.append(TestResult(
                test_name=test_file,
                status="error",
                duration=0.0,
                output=stdout[:500] if stdout else "",
                error_message=stderr[:500],
                test_file=test_file,
            ))
        
        return results
    
    def run_verification(
        self,
        test_path: str,
        expected_status: str = "passed",
    ) -> bool:
        """Run verification test and check expected status.
        
        Args:
            test_path: Path to test file
            expected_status: Expected test status
            
        Returns:
            True if test passed with expected status
        """
        results = self.run_tests([test_path])
        
        if not results:
            return False
        
        # Check if all tests have expected status
        return all(r.status == expected_status for r in results)
    
    def get_test_summary(self, results: list[TestResult]) -> dict:
        """Get summary of test results.
        
        Args:
            results: List of test results
            
        Returns:
            Summary dictionary
        """
        by_status = {}
        for r in results:
            if r.status not in by_status:
                by_status[r.status] = []
            by_status[r.status].append(r)
        
        return {
            "total_tests": len(results),
            "by_status": {k: len(v) for k, v in by_status.items()},
            "passed": len(by_status.get("passed", [])),
            "failed": len(by_status.get("failed", [])),
            "errors": len(by_status.get("error", [])),
            "skipped": len(by_status.get("skipped", [])),
            "details": [r.to_dict() for r in results[:10]],
        }
