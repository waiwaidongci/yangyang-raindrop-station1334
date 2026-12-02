from enum import StrEnum


class Role(StrEnum):
    ANALYST = "analyst"
    REVIEWER = "reviewer"
    READER = "reader"
    AUDITOR = "auditor"


class RunState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Verdict(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class AuditStratum(StrEnum):
    FLAGGED = "flagged"
    NORMAL = "normal"


class AuditAnswer(StrEnum):
    ABNORMAL = "abnormal"
    NORMAL = "normal"


class UnknownReason(StrEnum):
    DISPATCHED_FIRST = "dispatched_first"
    VOIDED = "voided"
    NOT_RETURNED = "not_returned"


class RoundState(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class SuspensionState(StrEnum):
    SUSPENDED = "suspended"
    CLEARED = "cleared"
