# v6 原仓运行环境

22个[SWE-bench Verified实例](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified)使用固定提交和原始回归测试补丁。每个归档保留上游许可。Docker构建分别核验SHA256SUMS和verified.sha256，历史工程使用Python 3.9.25和锁定的依赖。其他工程沿用Python 3.12。

| 题号 | 实例与基线仓库 | 许可 | 基线下载 SHA-256 | 官方 test_patch 文本 SHA-256 |
| --- | --- | --- | --- | --- |
| E1015 | [pytest-dev__pytest-10356](https://github.com/pytest-dev/pytest/tree/3c1534944cbd34e8a41bc9e76818018fadefc9a1) | MIT | `120e1af522d5ebd2bf720d65cd953767c32139e59517b8f1bbdc3bd9d0aa45c4` | `547d6960987bcf7820991b7c56d3c7245275789ab0f1cb352e7d1486d2fe9d79` |
| E1016 | [sympy__sympy-18199](https://github.com/sympy/sympy/tree/ba80d1e493f21431b4bf729b3e0452cd47eb9566) | BSD-3-Clause，附上游第三方声明 | `b108c30a3cde7775a546f97d312e127e8a68fbc5f0c1cc682242a517b599ba96` | `db4bdcc155293932ebf3b6817871e3b596710eda869918986e4498d045570287` |
| E1017 | [django__django-10554](https://github.com/django/django/tree/14d026cccb144c6877294ba4cd4e03ebf0842498) | BSD-3-Clause | `3efa89f75075e70927588cb2d7ab4cc9b08d8d4df91823ae98d3b7b15e9dfb3b` | `bdea7d62eb6235551316d487dd221468aa85be398d436546e512c31cbc9521aa` |
| E1018 | [django__django-11400](https://github.com/django/django/tree/1f8382d34d54061eddc41df6994e20ee38c60907) | BSD-3-Clause | `7d14bb8903887a6e06bc78d9ed96e06075952bb59c638b6b64efd91e25d7d21b` | `a2bb4f19da1563005ccec4a3a767d7bb0822ea7044e5da723ff01bb26a1b5d6a` |
| E1019 | [django__django-11885](https://github.com/django/django/tree/04ac9b45a34440fa447feb6ae934687aacbfc5f4) | BSD-3-Clause | `e962b5b8d476891ed903b1976d28adf6d9ee4830f5822d59ba30f66fa85c9a5e` | `5f60c281419f91c9fc2500b83cf1c48b47a26673c5f5030039a99ea6dd9e9a26` |
| E1020 | [django__django-12325](https://github.com/django/django/tree/29c126bb349526b5f1cd78facbe9f25906f18563) | BSD-3-Clause | `0b96a48823f64cedf3ac0d9eee9de5276d6e1d78b2e031e09dde31ab82b35dd9` | `90884d00181ceeb30fb0b84b8a77961e6ad444209a9e3e3b35b27f8698fbc2ee` |
| E1021 | [django__django-13128](https://github.com/django/django/tree/2d67222472f80f251607ae1b720527afceba06ad) | BSD-3-Clause | `e16ab582900a50b03e9e0504b09f4e10c55d146d9b1466e3092aab50861e3c88` | `6be2619209095900dc622d9acf413b7244dbbcb1805d70946828770acc949302` |
| E1022 | [django__django-13344](https://github.com/django/django/tree/e39e727ded673e74016b5d3658d23cbe20234d11) | BSD-3-Clause | `e5abee1b7fa0160dfe6e77566184bcc8cb540056300acf93398c8d9d927a904d` | `f5a64bd24eaf102fc5e6fce0aa0bcc5ce6dd8a7d3a5c63e91f52e3375dc756dd` |
| E1023 | [django__django-14631](https://github.com/django/django/tree/84400d2e9db7c51fee4e9bb04c028f665b8e7624) | BSD-3-Clause | `0d0069541cf1f8810305ee830a5170afd34584da050b9ef9e38a310f5fefc282` | `e772038448f76dd6e393700751d8b84d4e607e6fd6ed1efcf6e030f3b401e20b` |
| E1024 | [django__django-15128](https://github.com/django/django/tree/cb383753c0e0eb52306e1024d32a782549c27e61) | BSD-3-Clause | `66c46356a53314a740dd83ca18afbba38be04c3b8b07c96b34fd674b3ce9f9a1` | `92699941d8f6203c55d151936ea74d3bf60385b4f986a6c8bee6bb57fce09874` |
| E1025 | [django__django-15503](https://github.com/django/django/tree/859a87d873ce7152af73ab851653b4e1c3ffea4c) | BSD-3-Clause | `f61a38e870b0ade6727e42c8c004bb710d802f777e410f27cb905a65ae143af7` | `4617c9bad5f36e9d8a89968bcba5d0db363435658518279a544cb4af2045dbea` |
| E1026 | [django__django-15957](https://github.com/django/django/tree/f387d024fc75569d2a4a338bfda76cc2f328f627) | BSD-3-Clause | `a5d557f112c6f29e3f6d9448f681db4ff8cd33a80c080119eb9c26450eacb1c5` | `f76861bbba77def35d4bbaea7365c934e93b265ba60df10d0cd522cc0541b028` |
| E1027 | [django__django-16263](https://github.com/django/django/tree/321ecb40f4da842926e1bc07e11df4aabe53ca4b) | BSD-3-Clause | `a67c7ef44d1b488e60512485c99cabe3a937cb2983395a685fe2aa6393c82fd6` | `f988938ad1feeae064f11fa1498b37e1743750d362c41eb207931719d4a3e914` |
| E1028 | [django__django-15268](https://github.com/django/django/tree/0ab58c120939093fea90822f376e1866fc714d1f) | BSD-3-Clause | `a116e182761d3fc1b8e8276ade1f840326d9c64baa8928dc2fba4e695f853977` | `0a855fa7c6dc1c032e107abf43a85ac09923308e7cb712ec1cadcd61b72f8266` |
| E1029 | [sympy__sympy-12489](https://github.com/sympy/sympy/tree/aa9780761ad8c3c0f68beeef3a0ce5caac9e100b) | BSD-3-Clause | `9ef5c8ced08228e826d80ae4d8a3105d0796881dcab5843c7c44f9dae4518406` | `1de086fee9b750797a13f7f20586ef09bb24fd9e0d769877535816edb625e8db` |
| E1030 | [sympy__sympy-13878](https://github.com/sympy/sympy/tree/7b127bdf71a36d85216315f80c1b54d22b060818) | BSD-3-Clause | `7eff2c58e95b5580c6ae8c4c1fbd0f6dd59cc65888b205a1e0e8f77d970d71b2` | `1d3b8456d196a822d7ab9903af873bd005077b8f03cc184fd4ea8f29037c94fc` |
| E1031 | [sympy__sympy-14248](https://github.com/sympy/sympy/tree/9986b38181cdd556a3f3411e553864f11912244e) | BSD-3-Clause | `1c0aec35806a63c3198334090f2baad4480d77dce2f17d23e6a18d704237af7e` | `477f70dcbc971aac43652ad84f83d73289d84ac77973c95698033121d1eb0dff` |
| E1032 | [sympy__sympy-17630](https://github.com/sympy/sympy/tree/58e78209c8577b9890e957b624466e5beed7eb08) | BSD-3-Clause | `d08b5a2ec0f42d987ede88f8791ebe87388996f3c38074fe8d68ee421bf2df53` | `534210411f2e68c4c70460ba311b6d0f56556d21cd88aa3016cc640c693d89f9` |
| E1033 | [pytest-dev__pytest-5787](https://github.com/pytest-dev/pytest/tree/955e54221008aba577ecbaefa15679f6777d3bf8) | MIT | `2e306fe72ffc90d1c4687dcaac3061492cdf8c5c4a4199adf25178eda7aaa10a` | `d52fd4f0b20355aa38d3b2f1041c183cc13cfd67f15aeb88ec007ec015a64b6f` |
| E1034 | [pytest-dev__pytest-6197](https://github.com/pytest-dev/pytest/tree/e856638ba086fcf5bebf1bebea32d5cf78de87b4) | MIT | `2a284c1057ed12f26d9573400eb0ece2351d54a0764017d4d0773ad0602e9519` | `ff4a1e755786cf5bd63efa0c860ae4c2be77a6ace6d1cdf33f11f2cab99d407f` |
| E1035 | [sphinx-doc__sphinx-7590](https://github.com/sphinx-doc/sphinx/tree/2e506c5ab457cba743bb47eb5b8c8eb9dd51d23d) | BSD-2-Clause | `6396e7853ca44fbeda6dd5faffcda82ee327f86f6f4e7ad33acb5e7cf7920d7e` | `77ee427a569addb63364093290096af046dffd77fa65fcc6f60197db7021d8da` |
| E1036 | [pydata__xarray-6992](https://github.com/pydata/xarray/tree/45c0a114e2b7b27b83c9618bc05b36afac82183c) | Apache-2.0 | `0f084f82da20e914b179eb79fce7959f85a541315e682e14dc6829f0be859232` | `41f0aead689f02738cecae41605836cb9e6aceb17e1e6c0e4b7ffa57191763a8` |

各题 cases.json 中的 FAIL_TO_PASS 和 PASS_TO_PASS 来自表中对应实例的同名字段，逐项匹配官方标识。起始版已通过的用例按回归计，两次均跳过的用例不计分，转人工复核。Django 使用测试名或用例说明首行，SymPy 按官方函数名合并同名结果，其余按 pytest nodeid。公开验证只运行题目指定的范围。

每份基线仅叠加对应实例的公开测试补丁。pytest的版本信息来自固定分发包。registry.json列出学生能编辑、会进入正式评分的原仓源码。公开验证另外加载学生测试，私有评分不会用学生文件替换原仓测试。

按项目列出的源码行数排除测试、空行、独立注释和文档字符串，完整仓库中的其余文件不计入。

| 题号 | 可编辑源码文件 | 有效代码行 |
| --- | ---: | ---: |
| E1015 | 22 | 10317 |
| E1016 | 16 | 10155 |
| E1017 | 16 | 10074 |
| E1018 | 14 | 11051 |
| E1019 | 17 | 10531 |
| E1020 | 15 | 10158 |
| E1021 | 19 | 11423 |
| E1022 | 77 | 10116 |
| E1023 | 22 | 11070 |
| E1024 | 15 | 11177 |
| E1025 | 16 | 10034 |
| E1026 | 9 | 11278 |
| E1027 | 14 | 11561 |
| E1028 | 25 | 10681 |
| E1029 | 21 | 10283 |
| E1030 | 19 | 10063 |
| E1031 | 16 | 10666 |
| E1032 | 27 | 10605 |
| E1033 | 29 | 10221 |
| E1034 | 29 | 10214 |
| E1035 | 7 | 10010 |
| E1036 | 8 | 10537 |
