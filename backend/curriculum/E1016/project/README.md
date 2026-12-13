# SymPy模n次根与方程求解

修复`sympy/ntheory/residue_ntheory.py`中的`nthroot_mod`，使上层方程求解器能得到零余数和合数模数下的完整解集。

在`tests/test_candidate.py`增加一个含重复素因子的例子，用小模数枚举核对解集，点击「完整验证」运行原仓公开测试。
