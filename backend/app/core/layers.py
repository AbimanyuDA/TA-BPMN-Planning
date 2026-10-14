from enum import StrEnum


class Layer(StrEnum):
    """Where a piece of code sits in the target project. Baseline mapping uses the first seven."""

    UI = "ui"
    STYLE = "style"
    API = "api"
    USECASE = "usecase"
    DB = "db"
    STATE = "state"
    TEST = "test"
    DOCS = "docs"
    CONFIG = "config"
