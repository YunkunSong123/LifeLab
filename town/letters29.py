"""0.29 social amendment. Use Windows ICU word boundaries, including Chinese."""

import ctypes
import json
from functools import lru_cache
from pathlib import Path

WORD_LIMIT = 300
SOCIAL_TOKENS = 1536
INSTRUCTION = f"{WORD_LIMIT}词内（中文按分词计，建议简短）"


@lru_cache(maxsize=1)
def amendment():
    path = Path(__file__).resolve().parents[1] / "plan/formal29-social.json"
    return json.loads(path.read_text("utf8"))


@lru_cache(maxsize=1)
def icu():
    lib = ctypes.WinDLL("icu.dll")
    integer, pointer = ctypes.c_int32, ctypes.c_void_p
    lib.ubrk_open.argtypes = [
        integer,
        ctypes.c_char_p,
        ctypes.c_wchar_p,
        integer,
        ctypes.POINTER(integer),
    ]
    lib.ubrk_open.restype = pointer
    for fn in (lib.ubrk_next, lib.ubrk_getRuleStatus, lib.ubrk_close):
        fn.argtypes = [pointer]
    lib.ubrk_close.restype = None
    return lib


def count_words(text):
    if not text:
        return 0
    lib = icu()
    status = ctypes.c_int32()
    buf = ctypes.create_unicode_buffer(text, len(text.encode("utf-16-le")) // 2 + 1)
    # UBRK_WORD; count numeric, letter, kana and ideographic word segments.
    it = lib.ubrk_open(1, b"zh_CN", buf, len(buf) - 1, ctypes.byref(status))
    if status.value > 0 or not it:
        raise RuntimeError("无法初始化中文分词")
    try:
        total = 0
        while lib.ubrk_next(it) != -1:
            if lib.ubrk_getRuleStatus(it) >= 100:
                total += 1
        return total
    finally:
        lib.ubrk_close(it)


def apply(view, key):
    prior = amendment()
    seed, day, *_ = key.split("/")
    if seed == "210801" and int(day) < 45:
        return
    if key not in prior["existing"]:
        prompt = view.messages[0]
        if "120字内" in prompt["content"]:
            prompt["content"] = prompt["content"].replace("120字内", INSTRUCTION)
            view.budget = SOCIAL_TOKENS
            view.message_words = WORD_LIMIT
    elif key == prior["recheck"]:
        # Reuse the exact original request hash and the first now-valid answer.
        view.message_words = WORD_LIMIT
