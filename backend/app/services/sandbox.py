"""Sandbox adapter interface for running repository tests.

The default adapter is explicitly disabled. The web process never executes
untrusted repository code. A real adapter requires an isolated ephemeral
runner with CPU, memory, time, network and filesystem limits and no access to
application secrets or environment variables.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class SandboxResult:
    executed: bool
    passed: bool | None
    summary: str
    output: str = ""


class SandboxAdapter(ABC):
    @abstractmethod
    async def run_tests(self, files: dict[str, str], command: list[str]) -> SandboxResult:
        ...


class DisabledSandbox(SandboxAdapter):
    """Default: code execution is disabled on the web service."""

    async def run_tests(self, files: dict[str, str], command: list[str]) -> SandboxResult:
        return SandboxResult(
            executed=False,
            passed=None,
            summary="Test execution is disabled: no isolated sandbox runner is configured. Tests were not run.",
        )


def get_sandbox() -> SandboxAdapter:
    return DisabledSandbox()
