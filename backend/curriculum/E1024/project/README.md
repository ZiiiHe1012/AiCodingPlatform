# Django · 合并查询时的别名冲突

复杂关联查询通过逻辑运算组合时，旧别名和目标别名可能重叠，引发断言失败或错误引用。

从django/db/models/sql/query.py追踪调用链。跟踪连接、过滤条件与子查询里对别名的引用，保证重命名后仍指向对应的表。

在tests/candidate/tests.py中增加独立回归测试。用左右表连接顺序不同的查询复现冲突，并说明为何仅删除断言不够。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/queries/models.py, tests/queries/tests.py。
