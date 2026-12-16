# pytest · 跨进程保留异常链与回溯

把测试报告序列化后传给另一个进程，接收侧只能看到最后一个异常，无法追溯根因。

从src/_pytest/reports.py追踪调用链。在测试与收集报告之间保留异常链、回溯位置和关联说明，兼容原有简单报告。

在tests/test_candidate.py中增加独立回归测试。对比显式异常原因和隐式上下文的往返结果，说明旧格式数据如何读取。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及testing/code/test_code.py, testing/code/test_excinfo.py, testing/conftest.py, testing/test_reports.py。
