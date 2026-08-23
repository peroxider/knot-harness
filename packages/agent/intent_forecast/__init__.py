"""Intent forecast: predictive intent modeling for agent suggestions.

Analyzes conversation patterns, user behavior, and context to predict
likely next actions, suggest relevant tools, and anticipate user needs.
Provides confidence-scored intent predictions to the agent for
proactive assistance.

Registered as ``ctx.intent_forecast`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class IntentPrediction:
    """A predicted user intent or next action.

    Parameters:
        intent: The predicted intent label (e.g. "run_tests", "fix_bug").
        confidence: Prediction confidence (0.0-1.0).
        suggested_tools: Tools likely needed for this intent.
        suggested_actions: Concrete actions to take.
        context_keywords: Keywords that triggered this prediction.
        rationale: Why this intent was predicted.
    """

    intent: str
    confidence: float = 0.0
    suggested_tools: list[str] = field(default_factory=list)
    suggested_actions: list[str] = field(default_factory=list)
    context_keywords: list[str] = field(default_factory=list)
    rationale: str = ""


@dataclass
class IntentPattern:
    """A learned pattern for intent prediction.

    Parameters:
        intent: The intent label.
        keywords: Trigger keywords for this intent.
        tool_sequence: Common tool sequence for this intent.
        weight: Pattern weight (higher = stronger signal).
        occurrence_count: How many times this pattern was observed.
    """

    intent: str
    keywords: list[str] = field(default_factory=list)
    tool_sequence: list[str] = field(default_factory=list)
    weight: float = 1.0
    occurrence_count: int = 0


BUILTIN_PATTERNS: dict[str, IntentPattern] = {
    "fix_bug": IntentPattern(
        intent="fix_bug",
        keywords=["bug", "error", "fix", "broken", "fails", "crash", "exception"],
        tool_sequence=["read", "grep", "edit", "bash"],
        weight=1.0,
    ),
    "run_tests": IntentPattern(
        intent="run_tests",
        keywords=["test", "run", "verify", "check", "pytest", "unittest"],
        tool_sequence=["bash"],
        weight=1.0,
    ),
    "refactor_code": IntentPattern(
        intent="refactor_code",
        keywords=["refactor", "clean", "improve", "simplify", "restructure"],
        tool_sequence=["read", "grep", "edit"],
        weight=1.0,
    ),
    "add_feature": IntentPattern(
        intent="add_feature",
        keywords=["add", "create", "implement", "new", "feature", "build"],
        tool_sequence=["write", "edit", "bash"],
        weight=1.0,
    ),
    "explore_codebase": IntentPattern(
        intent="explore_codebase",
        keywords=["find", "search", "where", "how", "what", "explore", "look"],
        tool_sequence=["grep", "glob", "read"],
        weight=1.0,
    ),
    "review_changes": IntentPattern(
        intent="review_changes",
        keywords=["review", "diff", "changes", "pr", "pull request", "commit"],
        tool_sequence=["bash", "read"],
        weight=1.0,
    ),
    "debug_issue": IntentPattern(
        intent="debug_issue",
        keywords=["debug", "investigate", "trace", "logs", "traceback"],
        tool_sequence=["read", "bash", "grep"],
        weight=1.0,
    ),
    "write_docs": IntentPattern(
        intent="write_docs",
        keywords=["document", "docstring", "readme", "docs", "comment", "explain"],
        tool_sequence=["read", "write", "edit"],
        weight=1.0,
    ),
    "dependency_work": IntentPattern(
        intent="dependency_work",
        keywords=["install", "update", "upgrade", "package", "dependency", "pip", "npm"],
        tool_sequence=["bash"],
        weight=1.0,
    ),
    "git_operation": IntentPattern(
        intent="git_operation",
        keywords=["commit", "push", "pull", "branch", "merge", "rebase", "stash"],
        tool_sequence=["bash"],
        weight=1.0,
    ),
}


class IntentForecaster:
    """Predicts user intent from conversation context and patterns.

    Maintains a set of intent patterns and scores incoming context
    against them to produce confidence-ranked predictions. Supports
    both built-in patterns and learned patterns from observation.
    """

    def __init__(self) -> None:
        self._patterns: dict[str, IntentPattern] = {}
        for name, pattern in BUILTIN_PATTERNS.items():
            self._patterns[name] = IntentPattern(
                intent=pattern.intent,
                keywords=list(pattern.keywords),
                tool_sequence=list(pattern.tool_sequence),
                weight=pattern.weight,
                occurrence_count=pattern.occurrence_count,
            )
        self._context_history: list[str] = []
        self._max_history = 100

    def predict(
        self,
        user_message: str,
        recent_tools: list[str] | None = None,
        max_predictions: int = 3,
        min_confidence: float = 0.1,
    ) -> list[IntentPrediction]:
        """Predict likely user intents from a message.

        Parameters:
            user_message: The user's latest message.
            recent_tools: Recently used tool names (for pattern matching).
            max_predictions: Maximum number of predictions to return.
            min_confidence: Minimum confidence threshold.

        Returns:
            Confidence-ranked list of intent predictions.
        """
        msg_lower = user_message.lower()
        recent_tools = recent_tools or []

        predictions: list[IntentPrediction] = []

        for pattern in self._patterns.values():
            keyword_matches = 0
            matched_keywords: list[str] = []
            for kw in pattern.keywords:
                if kw in msg_lower:
                    keyword_matches += 1
                    matched_keywords.append(kw)

            if keyword_matches == 0:
                continue

            keyword_ratio = keyword_matches / len(pattern.keywords)
            confidence = keyword_ratio * pattern.weight

            tool_match = 0
            for tool in recent_tools:
                if tool in pattern.tool_sequence:
                    tool_match += 1
            if tool_match > 0:
                confidence = min(1.0, confidence + 0.1 * tool_match)

            if confidence >= min_confidence:
                kw_str = ", ".join(matched_keywords[:3])
                rationale = (
                    f"Matched keywords: {kw_str}"
                    f" ({keyword_matches}/{len(pattern.keywords)})"
                )
                if tool_match:
                    rationale += f"; recent tools match ({tool_match})"

                predictions.append(IntentPrediction(
                    intent=pattern.intent,
                    confidence=round(confidence, 3),
                    suggested_tools=list(pattern.tool_sequence),
                    suggested_actions=self._get_actions_for_intent(pattern.intent),
                    context_keywords=matched_keywords,
                    rationale=rationale,
                ))

        predictions.sort(key=lambda p: p.confidence, reverse=True)
        self._context_history.append(msg_lower)
        if len(self._context_history) > self._max_history:
            self._context_history.pop(0)

        return predictions[:max_predictions]

    def predict_top(self, user_message: str, recent_tools: list[str] | None = None) -> IntentPrediction | None:
        """Get the single highest-confidence prediction, or None."""
        predictions = self.predict(user_message, recent_tools, max_predictions=1)
        return predictions[0] if predictions else None

    def learn_pattern(
        self,
        intent: str,
        keywords: list[str],
        tool_sequence: list[str] | None = None,
    ) -> IntentPattern:
        """Register a new intent pattern or reinforce an existing one.

        If the pattern already exists, its weight and occurrence count
        are incremented.
        """
        if intent in self._patterns:
            existing = self._patterns[intent]
            existing.keywords.extend(kw for kw in keywords if kw not in existing.keywords)
            existing.occurrence_count += 1
            existing.weight = min(5.0, existing.weight + 0.2)
            return existing

        pattern = IntentPattern(
            intent=intent,
            keywords=list(keywords),
            tool_sequence=list(tool_sequence or []),
            weight=1.0,
            occurrence_count=1,
        )
        self._patterns[intent] = pattern
        return pattern

    def list_patterns(self) -> list[IntentPattern]:
        """List all registered intent patterns."""
        return sorted(
            self._patterns.values(),
            key=lambda p: (p.weight, p.occurrence_count),
            reverse=True,
        )

    def get_pattern(self, intent: str) -> IntentPattern | None:
        """Get a specific intent pattern."""
        return self._patterns.get(intent)

    def _get_actions_for_intent(self, intent: str) -> list[str]:
        """Get suggested actions for a known intent."""
        action_map: dict[str, list[str]] = {
            "fix_bug": ["Read the error output", "Locate the source", "Apply the fix", "Verify with tests"],
            "run_tests": ["Run the test suite", "Review failures", "Fix failing tests", "Re-run to confirm"],
            "refactor_code": ["Read the current code", "Identify cleanup targets", "Apply refactoring", "Run tests"],
            "add_feature": ["Read existing code", "Design the implementation", "Write the code", "Add tests"],
            "explore_codebase": ["Search for relevant files", "Read key files", "Trace the execution path"],
            "review_changes": ["Check git diff", "Review each change", "Verify correctness", "Suggest improvements"],
            "debug_issue": ["Read error messages", "Check logs", "Trace execution", "Identify root cause"],
            "write_docs": ["Read the code to document", "Write documentation", "Review for accuracy"],
            "dependency_work": ["Check current versions", "Update dependency spec", "Install and test"],
            "git_operation": ["Check git status", "Stage changes", "Commit with message", "Push if needed"],
        }
        return action_map.get(intent, [])

    def clear_history(self) -> None:
        """Clear context history."""
        self._context_history.clear()

    def clear_patterns(self) -> None:
        """Reset patterns to built-in defaults only."""
        self._patterns.clear()
        for name, pattern in BUILTIN_PATTERNS.items():
            self._patterns[name] = IntentPattern(
                intent=pattern.intent,
                keywords=list(pattern.keywords),
                tool_sequence=list(pattern.tool_sequence),
                weight=pattern.weight,
            )


class IntentForecastComponent:
    """Agent-plane intent forecasting service.

    Analyzes user messages and conversation context to predict likely
    next actions, suggest relevant tools, and anticipate user needs.
    Uses keyword-based pattern matching with confidence scoring.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._forecaster: IntentForecaster | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        self._forecaster = IntentForecaster()

        service = {
            "predict": self._forecaster.predict,
            "predict_top": self._forecaster.predict_top,
            "learn_pattern": self._forecaster.learn_pattern,
            "list_patterns": self._forecaster.list_patterns,
            "get_pattern": self._forecaster.get_pattern,
            "clear_history": self._forecaster.clear_history,
            "clear_patterns": self._forecaster.clear_patterns,
            "IntentPrediction": IntentPrediction,
            "IntentPattern": IntentPattern,
        }
        dispose = ctx.parent.register("intent_forecast", service)
        return dispose


component = IntentForecastComponent()