# Django · 多表继承下的父链与主键识别

子模型同时声明父表链接和普通一对一关系时，模型构建可能把业务字段识别成父链。

从django/db/models/base.py追踪调用链。区分显式parent_link与普通关系，保留自动创建父链接和模型检查。

在tests/candidate/tests.py中增加独立回归测试。交换两个字段的声明顺序，说明依赖第一个匹配字段会漏掉哪种情况。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/invalid_models_tests/test_models.py, tests/invalid_models_tests/test_relative_fields.py, tests/migrations/test_state.py。
