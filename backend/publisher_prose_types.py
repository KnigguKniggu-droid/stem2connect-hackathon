"""The contract between a publisher-specific result binder and Workbench."""

from dataclasses import dataclass
from decimal import Decimal
import operator
from typing import Literal


Direction = Literal["SUPPORTS", "REFUTES"]


@dataclass(frozen=True)
class PublisherSpan:
    quote: str
    locator: str
    anchor: str


@dataclass(frozen=True)
class PublisherResult:
    summary: str
    excerpts: tuple[PublisherSpan, ...] = ()
    stance: Direction | None = None


def comparison_stance(value: Decimal, relation: str, threshold: Decimal) -> Direction:
    direction = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "=": operator.eq}[relation]
    return "SUPPORTS" if direction(value, threshold) else "REFUTES"
