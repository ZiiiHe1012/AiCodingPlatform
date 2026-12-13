# v4 原仓运行环境

镜像使用两个 SWE-bench Verified 实例的完整基线工程，并叠加数据集公开的 `test_patch`。每个归档保留上游仓库根目录中的 `LICENSE`。Docker 构建逐包核验同目录 `SHA256SUMS`。历史工程使用 Python 3.9.25 和 `requirements.txt` 锁定的依赖，其他工程沿用 Python 3.12。 [SWE-bench Verified 数据集](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified)

| 题号 | 实例与基线仓库 | 许可 | 基线下载 SHA-256 | 官方 test_patch 文本 SHA-256 |
| --- | --- | --- | --- | --- |
| E1015 | [pytest-dev__pytest-10356](https://github.com/pytest-dev/pytest/tree/3c1534944cbd34e8a41bc9e76818018fadefc9a1) | MIT | `120e1af522d5ebd2bf720d65cd953767c32139e59517b8f1bbdc3bd9d0aa45c4` | `547d6960987bcf7820991b7c56d3c7245275789ab0f1cb352e7d1486d2fe9d79` |
| E1016 | [sympy__sympy-18199](https://github.com/sympy/sympy/tree/ba80d1e493f21431b4bf729b3e0452cd47eb9566) | BSD-3-Clause，附上游第三方声明 | `b108c30a3cde7775a546f97d312e127e8a68fbc5f0c1cc682242a517b599ba96` | `db4bdcc155293932ebf3b6817871e3b596710eda869918986e4498d045570287` |

E1015 的公开测试补丁修改 `testing/test_mark.py`。构建时从固定 pytest 分发包复制 setuptools-scm 的版本元数据 `_pytest/_version.py`，供未带 Git 历史的 checkout 导入。E1016 修改 `sympy/ntheory/tests/test_residue.py` 和 `sympy/solvers/tests/test_solveset.py`。归档内的实现文件保持各基线提交的内容。
