"""Evidence Ledger & deterministic rule runner (silent pass, verbose fail)."""
from __future__ import annotations

from typing import Any, Dict, List

from backend.harness.contracts import EvidenceRule


class EvidenceLedger:
    """Runs registered EvidenceRules after every LLM extraction, model-agnostically."""

    def __init__(self, rules: List[EvidenceRule] | None = None) -> None:
        self._rules: List[EvidenceRule] = list(rules or [])

    def add_rule(self, rule: EvidenceRule) -> None:
        self._rules.append(rule)

    def verify(self, draft: Dict[str, Any], raw_transcript_text: str) -> List[Dict[str, Any]]:
        """Execute all rules statelessly. Clean fields emit nothing; failures return explicit details."""
        findings: List[Dict[str, Any]] = []
        for rule in self._rules:
            rule_findings = rule.evaluate(draft, raw_transcript_text)
            if rule_findings:
                findings.extend(rule_findings)
        return findings
