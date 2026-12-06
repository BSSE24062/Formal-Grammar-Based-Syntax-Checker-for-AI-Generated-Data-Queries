"""
Clean, formatted test runner for all unittest suites under tests/.

Usage:
    python run_tests.py       # Compact summary table grouped by test suite
    python run_tests.py -v    # Clean line-by-line list of all 52 tests
"""

import io
import os
import sys
import time
import unittest


ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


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


def run_formatted_tests(verbose=False):
    loader = unittest.TestLoader()
    discovered = loader.discover(os.path.join(ROOT_DIR, "tests"))
    tests = list(_iter_tests(discovered))

    result = TrackingResult()
    start = time.perf_counter()

    # Capture any print() output from tested functions so the report stays clean.
    original_stdout = sys.stdout
    for test in tests:
        sys.stdout = io.StringIO()
        try:
            test.run(result)
        finally:
            sys.stdout = original_stdout

    elapsed = time.perf_counter() - start

    # Group results by (module_name, class_name) while preserving order.
    grouped = {}
    for test, status, detail in result.records:
        key = f"{test.__class__.__module__}.{test.__class__.__name__}"
        grouped.setdefault(key, []).append((test, status, detail))

    print("=" * 64)
    print("SQL SYNTAX CHECKER - TEST RESULTS")
    print("=" * 64)

    total_passed = 0
    total_count = len(result.records)

    for group_name, items in grouped.items():
        passed_in_group = sum(1 for _, status, _ in items if status == "PASS")
        total_passed += passed_in_group
        group_tag = "PASS" if passed_in_group == len(items) else "FAIL"
        print(f"[{group_tag}] {group_name:<45} {passed_in_group:>2}/{len(items):<2} passed")

        if verbose:
            for test, status, _ in items:
                label = _format_test_name(test._testMethodName)
                print(f"       [{status}] {label}")

    # Show exact tracebacks only if something failed or errored.
    failures = [(t, s, d) for t, s, d in result.records if s in {"FAIL", "ERROR"}]
    if failures:
        print("\n" + "-" * 64)
        print("FAILURE DETAILS")
        print("-" * 64)
        for test, status, detail in failures:
            print(f"\n[{status}] {test.id()}")
            print(detail.strip())

    print("-" * 64)
    overall = "ALL TESTS PASSED" if total_passed == total_count else "SOME TESTS FAILED"
    print(f"{overall}: {total_passed}/{total_count} passed in {elapsed:.3f}s")
    print("=" * 64)

    return 0 if total_passed == total_count else 1


if __name__ == "__main__":
    is_verbose = "-v" in sys.argv or "--verbose" in sys.argv
    sys.exit(run_formatted_tests(verbose=is_verbose))
