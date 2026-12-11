from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Entry:
    path: str
    size: int
    packed: int
    container: Any = field(repr=False, compare=False)
    meta: Any = field(repr=False, compare=False, default=None)

    @property
    def name(self):
        return self.path.rsplit("/", 1)[-1]

    @property
    def ext(self):
        name = self.name
        return name.rsplit(".", 1)[-1].lower() if "." in name else ""


class ContainerError(ValueError):
    pass


class KeyRequired(ContainerError):
    pass


class WrongKey(ContainerError):
    pass


def clean_mount(mount):
    text = mount.replace("\\", "/")
    while text.startswith("../"):
        text = text[3:]
    while text.startswith("./"):
        text = text[2:]
    return text.lstrip("/")


def sane_text(text):
    return all(32 <= ord(char) < 127 for char in text)
