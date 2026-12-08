"""_key_to_name 的修飾鍵正規化

pynput 回報的 char 跟著當下的 Shift / Ctrl / Alt 狀態跑（它內部用
`GetAsyncKeyState` 組出 (shift, ctrl, alt) 再查不同的佈局表），所以同一顆
實體鍵按住修飾鍵時會變臉：`1`→`!`、`a`→`\\x01`、Ctrl+數字甚至直接變 None。

直接拿那個 char 去查技能，使用者按著 Ctrl 就什麼都觸發不了。

這支釘住兩件事：

- 一般字元鍵會被正規化回「沒按修飾鍵時」的字元
- **F 鍵與 numpad 不經過正規化** —— 整顆 key 丟進 `canonical()` 會把
  `Key.f1` 變成 `VK112`、`NUM+` 變成 `+`，那是比原 bug 更糟的退化
"""

import pytest

from src.ui.hotkey_manager import _key_to_name


class _FakeKey:
    """模擬 pynput 的 KeyCode / Key（只帶 _key_to_name 會看的欄位）"""

    def __init__(self, *, name=None, vk=None, char=None, scan=None):
        if name is not None:
            self.name = name
        self.vk = vk
        self.char = char
        self._scan = scan


class _FakeListener:
    """模擬 keyboard.Listener.canonical：依 scan 回「無修飾」字元"""

    #  scan → 無修飾字元
    BASE = {2: "1", 3: "2", 12: "-", 53: "/", 30: "a", 16: "q"}

    def __init__(self, raises=False):
        self._raises = raises

    def canonical(self, key):
        if self._raises:
            raise RuntimeError("layout query failed")
        base = self.BASE.get(getattr(key, "_scan", None))
        return _FakeKey(char=base, vk=key.vk, scan=key._scan)


# ════════════════════════════════════════════════════════════
# 一般字元鍵：修飾鍵不該改變名稱
# ════════════════════════════════════════════════════════════

@pytest.mark.parametrize("label, char, scan, expect", [
    ("單按 1",        "1",    2,  "1"),
    ("Shift+1 → !",   "!",    2,  "1"),
    ("Ctrl+1 → None", None,   2,  "1"),   # Ctrl+數字 pynput 回 None
    ("單按 a",        "a",   30,  "a"),
    ("Shift+a → A",   "A",   30,  "a"),
    ("Ctrl+a → \\x01", "\x01", 30, "a"),
    ("Shift+/ → ?",   "?",   53,  "/"),
    ("Shift+- → _",   "_",   12,  "-"),
])
def test_modifier_does_not_change_name(label, char, scan, expect):
    key = _FakeKey(vk=65, char=char, scan=scan)
    assert _key_to_name(key, _FakeListener()) == expect, label


def test_same_physical_key_is_stable_across_modifiers():
    """同一顆鍵在四種修飾狀態下必須得到同一個名稱 —— 這是整個修正的重點"""
    names = {
        _key_to_name(_FakeKey(vk=49, char=c, scan=2), _FakeListener())
        for c in ("1", "!", None)
    }
    assert names == {"1"}, f"同一顆鍵給出多個名稱: {names}"


# ════════════════════════════════════════════════════════════
# 不可退化：F 鍵與 numpad 不走正規化
# ════════════════════════════════════════════════════════════

def test_function_key_keeps_its_name():
    """Key.f1 有 .name，必須原樣回傳

    整顆丟進 canonical() 會得到 KeyCode(vk=112)、.name 變 None，
    名稱就從 "f1" 變 "VK112" —— 所有 F 鍵的既有綁定會一起失效。
    """
    assert _key_to_name(_FakeKey(name="f1", vk=112), _FakeListener()) == "f1"
    assert _key_to_name(_FakeKey(name="space", vk=32), _FakeListener()) == "space"


@pytest.mark.parametrize("vk, expect", [
    (96, "NUM0"), (105, "NUM9"),
    (107, "NUM+"),   # canonical 會把它變成 '+' 並丟掉 vk，與主鍵盤 + 撞名
    (109, "NUM-"),
    (106, "NUM*"),
])
def test_numpad_bypasses_canonical(vk, expect):
    """numpad 以 vk 辨識，不可被 canonical 的字元結果覆蓋"""
    key = _FakeKey(vk=vk, char="+", scan=0x4E)
    assert _key_to_name(key, _FakeListener()) == expect


# ════════════════════════════════════════════════════════════
# 退路
# ════════════════════════════════════════════════════════════

def test_no_listener_falls_back_to_raw_char():
    """還沒 start() / 測試情境下沒有 listener → 維持舊行為，不可炸"""
    assert _key_to_name(_FakeKey(vk=49, char="!", scan=2), None) == "!"


def test_canonical_failure_falls_back_to_raw_char():
    """佈局查詢失敗不可讓快捷鍵整個失效"""
    key = _FakeKey(vk=49, char="!", scan=2)
    assert _key_to_name(key, _FakeListener(raises=True)) == "!"


def test_unknown_key_falls_back_to_vk_label():
    key = _FakeKey(vk=255, char=None, scan=None)
    assert _key_to_name(key, _FakeListener()) == "VK255"


def test_completely_unidentifiable_key():
    assert _key_to_name(_FakeKey(vk=None, char=None), _FakeListener()) == "UNKNOWN"
