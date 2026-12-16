# Django · 异步请求链中的响应传递

异步请求经过缓存、会话或安全中间件时，响应钩子可能拿到尚未等待的协程。

从django/middleware/cache.py追踪调用链。让同步和异步处理链都把真正的响应交给响应钩子，保留短路和异常行为。

在tests/candidate/tests.py中增加独立回归测试。记录混合中间件的调用顺序，解释同步适配层与异步边界放在哪里。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及tests/cache/tests.py, tests/deprecation/test_middleware_mixin.py, tests/runtests.py。
