from _pytest.reports import TestReport


def test_plain_report():
    report = TestReport('test.py::test_case', ('test.py', 0, 'test_case'), {}, 'passed', None, 'call')
    restored = TestReport._from_json(report._to_json())
    assert restored.nodeid == report.nodeid
    assert restored.passed
