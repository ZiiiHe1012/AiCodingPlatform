# pytest测试类的标记继承

修复`src/_pytest/mark/structures.py`，让测试类按继承顺序收集自身和多个基类的标记。给子类写入标记时，父类和兄弟类的标记应保持不变。

在`tests/test_candidate.py`增加一个多继承反例，点击「完整验证」运行原仓公开测试。
