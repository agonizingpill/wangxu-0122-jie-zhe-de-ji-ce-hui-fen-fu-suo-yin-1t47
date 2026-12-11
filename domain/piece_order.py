"""``domain.piece_order`` 别名模块：计件单（piece order）入口。

实现全部在 :mod:`domain.piecework`，此处通过星号重导出全部公共 API，
使 ``from domain.piece_order import settle, run_trial, sign, ...`` 可用。
"""
from domain.piecework import *  # noqa: F401,F403
