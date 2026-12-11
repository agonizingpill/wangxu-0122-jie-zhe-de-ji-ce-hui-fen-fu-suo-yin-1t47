# Tests

Run `python3 -m unittest discover -v` from the project directory. The suite opens temporary stores and does not require the deployed API.

Where pytest is already available, `pytest -q` may run the same unittest-compatible suite. Deployment and the standard-library test runner require no package installation. Use `python3 -m app demo` to replay the domain example as a JSON document.

`tests/test_piecework.py` covers the 水口计件单 contract: the 48 宗 / 96 笔点算结构、每宗一个整工分、双有效资格与余队归属、20 次试算至少 19 次 ≤ 12ms、签单/撤幅并发的整单快照一致性、原单号重试幂等（含并发同单号）与签时归属冻结。独立 SLO 复核：`python3 bench_piecework.py`（退出码 0 表示达标）。
