# Django · 精简计数查询中的无用标注

带有多层标注的查询只需返回数量，生成的SQL却仍计算无关表达式。筛掉多余列时又不能删除过滤和分组依赖。

从django/db/models/sql/query.py追踪调用链。沿表达式、筛选条件和聚合之间的引用找出真正需要的标注。

在tests/candidate/tests.py中增加独立回归测试。给出一个不能删除的间接引用，比较改动前后的SQL和计数结果。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/aggregation/tests.py。
