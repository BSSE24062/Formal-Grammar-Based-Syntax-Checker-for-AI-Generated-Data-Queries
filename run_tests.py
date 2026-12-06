"""
Clean, formatted test runner for all unittest suites under tests/.

Usage:
    python run_tests.py       # Compact summary table grouped by test suite
    python run_tests.py -v    # Detailed list showing SQL/Input, Expected, and Achieved
"""

import io
import os
import sys
import time
import unittest


ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import src.tokenizer as tokenizer_mod
from src.parser_base import QuerySyntaxError
from src.query_parser import QueryParser


GROUP_ORDER = {
    "test_valid_cases.TestValidQueries": (1, "Valid SQL Test Cases (10)"),
    "test_invalid_cases.TestInvalidQueries": (2, "Invalid SQL Test Cases (10)"),
    "test_edge_cases.TestEdgeCases": (3, "Edge Cases & Precedence Tests (10)"),
    "test_tokenizer.TestTokenizerValidCases": (4, "DFA Tokenizer - Valid Cases (8)"),
    "test_tokenizer.TestTokenizerInvalidCases": (5, "DFA Tokenizer - Invalid Cases (9)"),
    "test_tokenizer.TestLLMClientAndHistory": (6, "History Logger & Gemini Client (5)"),
}


class TrackingResult(unittest.TestResult):
    """Collects pass/fail/error status per test without noisy default output."""

    def __init__(self):
        super().__init__()
        self.records = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.records.append((test, "PASS", ""))

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.records.append((test, "FAIL", self._exc_info_to_string(err, test)))

    def addError(self, test, err):
        super().addError(test, err)
        self.records.append((test, "ERROR", self._exc_info_to_string(err, test)))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.records.append((test, "SKIP", reason))


def _iter_tests(suite):
    """Flatten nested unittest suites into individual TestCase objects."""
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_tests(item)
        else:
            yield item


def _format_test_name(method_name):
    """Turn 'test_01_select_star' into '01. select star'."""
    name = method_name
    if name.startswith("test_"):
        name = name[5:]
    parts = name.split("_", 1)
    if len(parts) == 2 and parts[0].isdigit():
        return f"{parts[0]}. {parts[1].replace('_', ' ')}"
    return name.replace("_", " ")


def _expected_label(test):
    """Return a short expected-outcome label based on the test suite/method."""
    cls_name = test.__class__.__name__
    method = test._testMethodName
    if cls_name == "TestValidQueries":
        return "Accepted"
    if cls_name == "TestInvalidQueries":
        return "Rejected"
    if cls_name == "TestEdgeCases":
        return "Rejected" if method.endswith("_rejected") else "Accepted"
    if cls_name == "TestTokenizerValidCases":
        return "Accepted (valid tokens)"
    if cls_name == "TestTokenizerInvalidCases":
        return "Rejected (lexical error)"
    return "Pass"


def _format_input(inputs):
    """Format captured SQL/input arguments concisely for display."""
    if not inputs:
        return "(mocked client / internal helper)"
    if len(inputs) == 1:
        val = inputs[0]
        return repr(val) if val == "" or not isinstance(val, str) else val
    first = repr(inputs[0]) if inputs[0] == "" or not isinstance(inputs[0], str) else inputs[0]
    return f"{len(inputs)} inputs (e.g. {first})"


def _format_achieved(events, status):
    """Format the actual observed outcome from the tokenizer/parser run."""
    if not events:
        return "All assertions passed" if status == "PASS" else f"Test {status}"

    # Combine parse outcomes with any lexical rejections that stopped before parsing.
    query_outcomes = []
    for stage, outcome, detail in events:
        if stage == "parse":
            query_outcomes.append((outcome, detail))
        elif stage == "tokenize" and outcome == "Rejected":
            query_outcomes.append((outcome, detail))

    chosen = query_outcomes if query_outcomes else [(o, d) for _, o, d in events]

    if len(chosen) == 1:
        outcome, detail = chosen[0]
        return f"{outcome} ({detail})"

    accepted = sum(1 for o, _ in chosen if o == "Accepted")
    rejected = sum(1 for o, _ in chosen if o == "Rejected")
    if rejected == len(chosen):
        return f"Rejected all {rejected} (e.g. {chosen[0][1]})"
    if accepted == len(chosen):
        return f"Accepted all {accepted}"
    return f"{accepted} Accepted, {rejected} Rejected"


def _run_with_capture(test, result):
    """Run one test while capturing SQL inputs and actual tokenizer/parser outcomes."""
    captured_inputs = []
    captured_events = []

    orig_tokenize = tokenizer_mod.tokenize
    orig_trace = tokenizer_mod.tokenize_with_trace
    orig_parse = QueryParser.parse_query

    test_mod = sys.modules.get(test.__class__.__module__)
    orig_mod_tokenize = getattr(test_mod, "tokenize", None) if test_mod else None
    orig_mod_trace = getattr(test_mod, "tokenize_with_trace", None) if test_mod else None

    def wrapped_tokenize(query):
        captured_inputs.append(query)
        try:
            tokens = orig_tokenize(query)
            captured_events.append(("tokenize", "Accepted", f"{max(0, len(tokens) - 1)} tokens"))
            return tokens
        except QuerySyntaxError as exc:
            captured_events.append(("tokenize", "Rejected", str(exc)))
            raise

    def wrapped_trace(query):
        captured_inputs.append(query)
        try:
            tokens, trace = orig_trace(query)
            captured_events.append(("tokenize", "Accepted", f"{max(0, len(tokens) - 1)} tokens, {len(trace)} DFA steps"))
            return tokens, trace
        except QuerySyntaxError as exc:
            captured_events.append(("tokenize", "Rejected", str(exc)))
            raise

    def wrapped_parse(self):
        try:
            orig_parse(self)
            captured_events.append(("parse", "Accepted", "Valid SQL syntax."))
        except QuerySyntaxError as exc:
            captured_events.append(("parse", "Rejected", str(exc)))
            raise

    tokenizer_mod.tokenize = wrapped_tokenize
    tokenizer_mod.tokenize_with_trace = wrapped_trace
    QueryParser.parse_query = wrapped_parse
    if test_mod is not None:
        if orig_mod_tokenize is not None:
            setattr(test_mod, "tokenize", wrapped_tokenize)
        if orig_mod_trace is not None:
            setattr(test_mod, "tokenize_with_trace", wrapped_trace)

    original_stdout = sys.stdout
    sys.stdout = io.StringIO()
    try:
        test.run(result)
    finally:
        sys.stdout = original_stdout
        tokenizer_mod.tokenize = orig_tokenize
        tokenizer_mod.tokenize_with_trace = orig_trace
        QueryParser.parse_query = orig_parse
        if test_mod is not None:
            if orig_mod_tokenize is not None:
                setattr(test_mod, "tokenize", orig_mod_tokenize)
            if orig_mod_trace is not None:
                setattr(test_mod, "tokenize_with_trace", orig_mod_trace)

    return captured_inputs, captured_events


def run_formatted_tests(verbose=False):
    loader = unittest.TestLoader()
    discovered = loader.discover(os.path.join(ROOT_DIR, "tests"))
    tests = list(_iter_tests(discovered))

    result = TrackingResult()
    traces = {}
    start = time.perf_counter()

    for test in tests:
        traces[test.id()] = _run_with_capture(test, result)

    elapsed = time.perf_counter() - start

    # Group results and sort into a logical report order.
    grouped = {}
    for test, status, detail in result.records:
        key = f"{test.__class__.__module__}.{test.__class__.__name__}"
        grouped.setdefault(key, []).append((test, status, detail))

    ordered_groups = sorted(
        grouped.items(),
        key=lambda kv: GROUP_ORDER.get(kv[0], (99, kv[0]))[0],
    )

    width = 78
    print("=" * width)
    print("SQL SYNTAX CHECKER - TEST SUITE RESULTS")
    print("=" * width)

    total_passed = 0
    total_count = len(result.records)

    for group_key, items in ordered_groups:
        passed_in_group = sum(1 for _, status, _ in items if status == "PASS")
        total_passed += passed_in_group
        group_tag = "PASS" if passed_in_group == len(items) else "FAIL"
        title = GROUP_ORDER.get(group_key, (99, group_key))[1]

        if not verbose:
            print(f"[{group_tag}] {title:<54} {passed_in_group:>2}/{len(items):<2} passed")
        else:
            print(f"\n[{group_tag}] {title} — {passed_in_group}/{len(items)} passed")
            print("-" * width)
            for test, status, _ in items:
                label = _format_test_name(test._testMethodName)
                inputs, events = traces[test.id()]
                print(f"  {label:<68} [{status}]")
                print(f"    SQL/Input : {_format_input(inputs)}")
                print(f"    Expected  : {_expected_label(test)}  |  Achieved : {_format_achieved(events, status)}")

    failures = [(t, s, d) for t, s, d in result.records if s in {"FAIL", "ERROR"}]
    if failures:
        print("\n" + "-" * width)
        print("FAILURE DETAILS")
        print("-" * width)
        for test, status, detail in failures:
            print(f"\n[{status}] {test.id()}")
            print(detail.strip())

    print("-" * width)
    overall = "ALL TESTS PASSED" if total_passed == total_count else "SOME TESTS FAILED"
    print(f"{overall}: {total_passed}/{total_count} passed in {elapsed:.3f}s")
    print("=" * width)

    return 0 if total_passed == total_count else 1


if __name__ == "__main__":
    is_verbose = "-v" in sys.argv or "--verbose" in sys.argv
    sys.exit(run_formatted_tests(verbose=is_verbose))
