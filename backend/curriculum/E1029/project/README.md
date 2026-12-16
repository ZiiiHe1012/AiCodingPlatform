# SymPy · 置换子类的构造与运算闭包

自定义Permutation子类创建或参与运算后变成基类，附加行为随之消失。

从sympy/combinatorics/permutations.py追踪调用链。追踪构造、工厂和运算结果的类型传播，保持置换的数值语义和基类接口。

在tests/test_candidate.py中增加独立回归测试。构造带额外方法的子类，证明只改构造入口会在哪个后续操作丢失类型。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及sympy/combinatorics/tests/test_permutations.py。
