# Django · 联合查询的排序与列投影

联合查询按标注列排序后，同一查询派生出的values_list()可能缺列或改变原查询结果。追踪投影、排序与子查询的编译顺序。

从django/db/models/sql/compiler.py追踪调用链。保证各分支的选列对应，并保持原查询可重复执行。

在tests/candidate/tests.py中增加独立回归测试。比较先执行原查询和先执行派生查询的结果。解释直接修改共享选列的后果。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/queries/test_qs_combinators.py。
