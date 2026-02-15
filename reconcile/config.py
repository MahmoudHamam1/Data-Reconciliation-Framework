"""Configuration dataclasses for the reconciliation engine."""

from __future__ import annotations

from dataclasses import dataclass, field


class ConfigurationError(Exception):
    """Raised when a required configuration parameter is missing or invalid."""


@dataclass
class NormalizationRule:
    """A single normalization transformation."""

    name: str  # e.g., "lowercase_uuids", "coalesce_nulls", "rename_columns"
    enabled: bool = True
    params: dict = field(default_factory=dict)


@dataclass
class FieldValidationRule:
    """A validation rule for a specific column."""

    column: str  # column name (post-normalization snake_case)
    type: str  # "uuid" | "date" | "numeric" | "pattern"
    pattern: str | None = None  # regex pattern (for type="pattern")


@dataclass
class ReconciliationConfig:
    """Holds all runtime parameters for a reconciliation run."""

    source_path: str
    target_path: str
    join_key: str
    column_mapping: dict[str, str] = field(default_factory=dict)
    normalization_rules: list[NormalizationRule] = field(default_factory=list)
    soft_delete_column: str | None = None
    chunk_size: int = 10_000
    output_format: str = "markdown"  # "markdown" | "json" | "both"
    field_validation_rules: list[FieldValidationRule] = field(default_factory=list)
    sync_direction: str = "source_to_target"  # "source_to_target" | "target_to_source" | "bidirectional"
    source_system_name: str = "source"
    target_system_name: str = "target"

    VALID_SYNC_DIRECTIONS = ("source_to_target", "target_to_source", "bidirectional")

    def __post_init__(self) -> None:
        self._validate()

    def _validate(self) -> None:
        for field_name in ("source_path", "target_path", "join_key"):
            value = getattr(self, field_name)
            if value is None or (isinstance(value, str) and not value.strip()):
                raise ConfigurationError(f"{field_name} is required")
        if self.sync_direction not in self.VALID_SYNC_DIRECTIONS:
            raise ConfigurationError(
                f"sync_direction must be one of {self.VALID_SYNC_DIRECTIONS}, got '{self.sync_direction}'"
            )
