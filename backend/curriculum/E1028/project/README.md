# Django · 合并迁移中的复合约束变更

多次变更复合唯一约束和联合索引时，迁移优化器保留了可以抵消的中间操作。

从django/db/migrations/operations/models.py追踪调用链。减少独立的重复操作，同时保留字段删除、改名等存在先后依赖的操作。

在tests/candidate/tests.py中增加独立回归测试。用两条只相差一次字段改名的迁移链说明优化边界，比较迁移前后的最终状态。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/migrations/test_autodetector.py。
