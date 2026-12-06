from __future__ import annotations


class DomainError(ValueError):
    code = "DOMAIN_ERROR"


class WorkflowStateError(DomainError):
    code = "WORKFLOW_STATE_ERROR"


class ConflictError(DomainError):
    code = "CONFLICT"


class ResourceNotFoundError(DomainError):
    code = "NOT_FOUND"