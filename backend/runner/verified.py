"""Run an official SWE-bench test selection inside the disposable checkout."""
import json
import os
import runpy
import sys
import unittest


class Results:
    def __init__(self, plan):
        self.plan = plan
        self.outcomes = {name: {} for group in ("FAIL_TO_PASS", "PASS_TO_PASS") for name in plan[group]}

    def record(self, name, identity, status):
        self.outcomes[name][identity] = status

    def report(self):
        def status(name):
            results = self.outcomes[name].values()
            if not results:
                return "M"
            # Shared Django descriptions can include disabled cache backends.
            return min(results, key="EFPS".index)
        return {group: "".join(status(name) for name in self.plan[group])
                for group in ("FAIL_TO_PASS", "PASS_TO_PASS")}


def run_django(results):
    from django.test.runner import DiscoverRunner

    names = {}

    def selected(suite):
        for test in suite:
            if isinstance(test, unittest.TestSuite):
                yield from selected(test)
                continue
            for label in (str(test), test.shortDescription()):
                if label in results.outcomes:
                    names[test.id()] = label
                    yield test
                    break

    class Result(unittest.TestResult):
        def record(self, test, status):
            if test.id() in names:
                results.record(names[test.id()], test.id(), status)

        def addSuccess(self, test):
            self.record(test, "P")
            super().addSuccess(test)

        def addFailure(self, test, err):
            self.record(test, "F")
            super().addFailure(test, err)

        def addSubTest(self, test, subtest, err):
            if err is not None:
                self.record(test, "F")
            super().addSubTest(test, subtest, err)

        def addError(self, test, err):
            self.record(test, "F")
            super().addError(test, err)

        def addSkip(self, test, reason):
            self.record(test, "S")
            super().addSkip(test, reason)

    build = DiscoverRunner.build_suite

    def build_suite(self, *args, **kwargs):
        return unittest.TestSuite(selected(build(self, *args, **kwargs)))

    DiscoverRunner.build_suite = build_suite
    DiscoverRunner.get_resultclass = lambda self: Result
    sys.path.insert(0, os.path.abspath("tests"))
    sys.argv = ["tests/runtests.py", "--parallel=1", "--verbosity=0", *results.plan["files"]]
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as exc:
        if exc.code not in (None, 0, 1):
            raise


def run_pytest(results):
    import pytest

    names = {}

    class Selection:
        @pytest.hookimpl(trylast=True)
        def pytest_collection_modifyitems(self, items):
            for item in items:
                # SWE-bench records the first whitespace-delimited token of pytest node IDs.
                name = item.name if results.plan["runner"] == "sympy" else item.nodeid.split(" ", 1)[0]
                if name in results.outcomes:
                    names[item.nodeid] = name
            items[:] = [item for item in items if item.nodeid in names]

        def pytest_runtest_logreport(self, report):
            test = report.nodeid
            if test not in names:
                return
            if report.skipped:
                results.record(names[test], test, "S")
            elif report.failed:
                results.record(names[test], test, "F" if report.when == "call" else "E")
            elif report.when == "call":
                results.record(names[test], test, "P")

    code = pytest.main(["-q", "--tb=no", "--disable-warnings", *results.plan["files"]], plugins=[Selection()])
    if code not in (0, 1):
        raise RuntimeError(f"pytest collection or execution error: {code}")


def run(plan):
    results = Results(plan)
    if plan["runner"] == "django":
        run_django(results)
    else:
        run_pytest(results)
    return results.report()


if __name__ == "__main__":
    plan = json.load(sys.stdin)
    with os.fdopen(os.dup(1), "w") as channel, open(os.devnull, "w") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
        json.dump(run(plan), channel)
