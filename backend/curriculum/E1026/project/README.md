# Django · 按父对象预取前几条关联记录

需要批量展示每位作者最近的两本书。给Prefetch传入已切片的查询会报错，直接对全部记录切片又会让部分作者没有结果。

从django/db/models/fields/related_descriptors.py追踪调用链。分别处理反向外键和双向多对多关系，保留每组的排序、起点和上限，避免逐父对象查询。

在tests/candidate/tests.py中增加独立回归测试。用数据量不均的两个分组比较全局截断与分组截断，说明数据库能力受限时怎样处理。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/prefetch_related/tests.py。
