from __future__ import annotations

from typing import Any, Protocol

from control_center.models import IntegrationConnection
from control_center.services.github import (
    github_request,
    installation_token,
    list_installation_repositories,
)


class GitProviderConnector(Protocol):
    provider: str

    async def list_repositories(
        self,
        connection: IntegrationConnection,
    ) -> list[dict[str, Any]]:
        pass

    async def get_access_token(self, connection: IntegrationConnection) -> str:
        pass

    async def request(
        self,
        connection: IntegrationConnection,
        method: str,
        path: str,
        **kwargs,
    ) -> Any:
        pass


class GitHubConnector:
    provider = "github"

    async def list_repositories(
        self,
        connection: IntegrationConnection,
    ) -> list[dict[str, Any]]:
        return await list_installation_repositories(connection)

    async def get_access_token(self, connection: IntegrationConnection) -> str:
        return await installation_token(connection)

    async def request(
        self,
        connection: IntegrationConnection,
        method: str,
        path: str,
        **kwargs,
    ) -> Any:
        return await github_request(connection, method, path, **kwargs)


class UnsupportedGitProvider:
    def __init__(self, provider: str) -> None:
        self.provider = provider

    async def list_repositories(self, connection: IntegrationConnection):
        raise NotImplementedError(
            f"{self.provider} connector is not implemented yet")

    async def get_access_token(self, connection: IntegrationConnection) -> str:
        raise NotImplementedError(
            f"{self.provider} connector is not implemented yet")

    async def request(self, connection: IntegrationConnection, method: str, path: str, **kwargs):
        raise NotImplementedError(
            f"{self.provider} connector is not implemented yet")


CONNECTORS: dict[str, GitProviderConnector] = {
    "github": GitHubConnector(),
}


def get_git_connector(provider: str) -> GitProviderConnector:
    """Return a connector; unsupported providers fail explicitly.

    GitLab, Gitea, and GitHub Enterprise can be added here without changing
    project/resource/run models or agent-facing tool contracts.
    """
    return CONNECTORS.get(provider, UnsupportedGitProvider(provider))
