"""Backward-compatible re-export of OrionReflect v4.0 (`orion_reflect.reflect`)."""

from toolchain.reflect.reflect import (
    OrionReflect,
    CACHE_PATH,
    DEFAULT_NMS_EXE,
    RE_DB_PATH,
    ROOT,
    ReflectSnapshot,
    SCHEMA_VERSION,
    UI_PAGE_CLASSIFIERS,
    classify_ui_page,
)

__all__ = [
    "OrionReflect",
    "CACHE_PATH",
    "DEFAULT_NMS_EXE",
    "RE_DB_PATH",
    "ROOT",
    "ReflectSnapshot",
    "SCHEMA_VERSION",
    "UI_PAGE_CLASSIFIERS",
    "classify_ui_page",
]

