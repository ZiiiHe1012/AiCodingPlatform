# SymPy · 矩阵差在多种输出中的符号一致性

相减的两个矩阵符号被输出为加上一个负倍数。需要统一文本、二维排版和LaTeX的表示。

从sympy/printing/latex.py追踪调用链。识别可提取的负号，保留括号、乘法顺序和矩阵元素访问的优先级。

在tests/test_candidate.py中增加独立回归测试。同时构造负系数乘积和嵌套减法，说明在字符串上替换负号会产生哪种误判。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及sympy/printing/pretty/tests/test_pretty.py, sympy/printing/tests/test_ccode.py, sympy/printing/tests/test_fcode.py, sympy/printing/tests/test_jscode.py, sympy/printing/tests/test_julia.py, sympy/printing/tests/test_latex.py, sympy/printing/tests/test_octave.py, sympy/printing/tests/test_rcode.py, sympy/printing/tests/test_str.py。
