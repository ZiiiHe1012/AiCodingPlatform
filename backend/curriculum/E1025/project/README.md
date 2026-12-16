# Django · JSON数字键与数组下标的消歧

对象的字符串键“0”和数组下标0在查询路径里被混为一谈，导致键存在性判断错误。

从django/db/models/fields/json.py追踪调用链。梳理单键、全部键和任意键查询，区分中间层数组索引与末端对象键。

在tests/candidate/tests.py中增加独立回归测试。为相同数字出现在对象和数组中的情况各建一个反例，说明各数据库路径语法的差异。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/model_fields/test_jsonfield.py。
