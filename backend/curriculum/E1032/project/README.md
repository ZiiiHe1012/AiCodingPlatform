# SymPy · 分块矩阵连乘中的零块维度

分块矩阵乘一次后，部分零矩阵退化成标量零。继续相乘时缺少行列信息。

从sympy/matrices/expressions/matexpr.py追踪调用链。定位矩阵加法、乘法及化简过程中零元素的类型变化，保留块的形状与符号维度。

在tests/test_candidate.py中增加独立回归测试。构造含非方形零块的连乘，比较逐步化简和最后化简的结果。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及sympy/matrices/expressions/tests/test_blockmatrix.py, sympy/matrices/expressions/tests/test_matadd.py。
