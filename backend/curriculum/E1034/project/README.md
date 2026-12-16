# pytest · 收集阶段的无关包导入

运行局部测试时，收集器会提前导入无关目录中的初始化模块，触发副作用并改变模块搜索路径。

从src/_pytest/python.py追踪调用链。区分目录遍历与真正的测试包收集，保留显式选择和正常包内导入。

在tests/test_candidate.py中增加独立回归测试。让无关包在导入时留下可见记录，对比运行单文件与运行整个目录的差别。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及testing/test_collection.py, testing/test_skipping.py。
