# Django · 禁用表单字段的动态初始值

动态时间初始值在渲染、清洗和变更检测中被重复求值，禁用字段可能得到与页面不一致的数据。

从django/forms/boundfield.py追踪调用链。统一取值行为，保留微秒精度策略、初始值缓存和可编辑字段的变更检测。

在tests/candidate/tests.py中增加独立回归测试。用可计数的初始值函数区分重复求值与时间格式化造成的偏差。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/forms_tests/tests/test_forms.py。
