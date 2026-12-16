pytest_plugins = ["pytester"]


def test_explicit_module(testdir):
    testdir.makepyfile(test_example='def test_ok(): pass')
    result = testdir.runpytest('test_example.py', '--collect-only', '-q')
    result.stdout.fnmatch_lines(['*test_example.py*test_ok*'])
