"""The audit engine: pure Python, no web, database or model code (docs/spec.md, Program rules).

The engine alone decides every status. It reaches courses only through the `CourseFacts` it is
given and rules only as `PublishedRules`.
"""

from audit_engine.audit import audit_program, discover
from audit_engine.prereqs import check_prereqs
from audit_engine.tree import UnsupportedFeature
from audit_engine.validate import validate

__all__ = ["UnsupportedFeature", "audit_program", "check_prereqs", "discover", "validate"]
