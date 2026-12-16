# Django · 管理后台关联筛选的排序优先级

后台的关联筛选把模型上定义的默认排序丢掉了。沿筛选器、字段和反向关系的选项生成过程找出原因。

从django/contrib/admin/filters.py追踪调用链。保留显式后台排序，未设置时尊重模型默认值，同时处理仅显示相关记录的筛选器。

在tests/candidate/tests.py中增加独立回归测试。用默认顺序和后台顺序相反的关联模型验证优先级，并解释在哪一层做回退。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/admin_filters/tests.py, tests/model_fields/tests.py。
