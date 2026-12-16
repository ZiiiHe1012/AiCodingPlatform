# xarray · 重置多重索引后的坐标一致性

重置多重索引后，Dataset可能保留已经不存在的坐标名，导致数据变量计数、访问或后续分组异常。

从xarray/core/dataset.py追踪调用链。处理整体和局部重置、丢弃与转换两种策略，同步Dataset和DataArray的索引、坐标及变量。

在tests/test_candidate.py中增加独立回归测试。构造带两个命名层级和附加坐标的数据集，比较部分重置、完全重置以及后续分组的行为。

点击「完整验证」会运行上游公开用例和你的测试。公开用例涉及xarray/tests/test_dataarray.py, xarray/tests/test_dataset.py, xarray/tests/test_groupby.py。
