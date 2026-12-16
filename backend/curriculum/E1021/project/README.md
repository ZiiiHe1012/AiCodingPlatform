# Django · 时间差表达式的类型推断

日期时间字段相减后继续参与时长计算，ORM会报字段类型混用。定位表达式解析和后端编译各自承担的职责。

从django/db/models/expressions.py追踪调用链。让同类时间值相减得到可组合的时长表达式，支持条件表达式和子查询。

在tests/candidate/tests.py中增加独立回归测试。分别测试纯日期和带时分秒的输入，说明过早推断类型会影响哪些嵌套表达式。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/expressions/tests.py。
