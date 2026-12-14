# -*- coding: utf-8 -*-
"""vools.sql.core.emitter — 独立的 "IR/语句 -> SQL 文本" 抽象与注册表。

2026-11-24 W2（计划 §3-W2 方言接入设计）：
现有 `Dialect` 抽象是"连接向"（create_connection/get_type_mapper/...），
不能直接承载 "IR -> SQL 文本" 的 emit 责任。本模块新增**独立**抽象
`SqlEmitter` 与注册入口 `register_emitter` / `get_emitter`，与
`register_dialect` **并存**，不给 `Dialect` 加必填抽象方法
（保护所有既有方言与第三方鸭子类型方言）。

方法：
    name            发射器名
    emit_node(ir)   IR 节点 -> SQL 文本；未知节点原样透传
    supports(feature)   能力查询（如 insert_with_hoist / cte_in_select）
"""
import abc
import threading

__all__ = [
    "SqlEmitter", "EmitterExistsError", "UnknownEmitterError",
    "register_emitter", "get_emitter", "has_emitter",
    "list_emitters", "unregister_emitter", "default_emitter_name",
]

_EMITTER_REGISTRY = {}
_DEFAULT_NAME = [None]
_LOCK = threading.RLock()


class EmitterExistsError(ValueError):
    pass


class UnknownEmitterError(KeyError):
    pass


class SqlEmitter(abc.ABC):
    """SQL 发射器抽象：把 IR 节点（dict）或语句文本发射成目标方言 SQL。

    与连接向的 `Dialect` 完全独立；实现方无需继承任何连接/类型映射接口。
    IR 节点约定为 dict（kind 字段区分节点类型）；实现必须对不认识的
    节点/语句**原样透传**（不做方言改写），保证任意 SQL 可安全穿过。
    """

    #: 发射器名（注册时以 register_emitter 的 name 为准，此类属性供实现声明）
    name = ""

    @abc.abstractmethod
    def emit_node(self, ir):
        """IR 节点 -> SQL 文本。未知节点原样透传。"""

    def supports(self, feature):
        """能力查询；未知 feature 一律 False（基类默认）。"""
        return False


def register_emitter(name, cls, default=False, override=False):
    """注册发射器类（或实例工厂可调用对象）。

    Args:
        name     : 发射器名（如 'spark' / 'postgres'）
        cls      : SqlEmitter 子类（或返回实例的可调用）
        default  : 同时设为默认发射器（首批 spark 为默认）
        override : 同名已注册时是否覆盖；False 抛 EmitterExistsError

    Returns:
        注册后的 name
    """
    if not name or not isinstance(name, str):
        raise ValueError("emitter name must be a non-empty str")
    if not (isinstance(cls, type) and issubclass(cls, SqlEmitter)) \
            and not callable(cls):
        raise ValueError("emitter must be a SqlEmitter subclass or callable")
    with _LOCK:
        if name in _EMITTER_REGISTRY and not override:
            raise EmitterExistsError(
                "emitter %r already registered (use override=True)" % name)
        _EMITTER_REGISTRY[name] = cls
        if default or _DEFAULT_NAME[0] is None:
            _DEFAULT_NAME[0] = name
    return name


def get_emitter(name=None, **kwargs):
    """取发射器实例；name 为 None 时返回默认发射器。"""
    with _LOCK:
        key = name if name is not None else _DEFAULT_NAME[0]
        if key is None or key not in _EMITTER_REGISTRY:
            raise UnknownEmitterError(
                "emitter %r not registered (have: %s)"
                % (key, ", ".join(sorted(_EMITTER_REGISTRY)) or "<empty>"))
        cls = _EMITTER_REGISTRY[key]
    inst = cls(**kwargs) if isinstance(cls, type) else cls()
    return inst


def has_emitter(name):
    with _LOCK:
        return name in _EMITTER_REGISTRY


def list_emitters():
    with _LOCK:
        return sorted(_EMITTER_REGISTRY)


def unregister_emitter(name):
    """注销；若注销的是默认发射器，默认顺延为剩余注册中的字母序最小者。"""
    with _LOCK:
        if name not in _EMITTER_REGISTRY:
            raise UnknownEmitterError("emitter %r not registered" % name)
        del _EMITTER_REGISTRY[name]
        if _DEFAULT_NAME[0] == name:
            _DEFAULT_NAME[0] = sorted(_EMITTER_REGISTRY)[0] \
                if _EMITTER_REGISTRY else None
    return True


def default_emitter_name():
    with _LOCK:
        return _DEFAULT_NAME[0]
