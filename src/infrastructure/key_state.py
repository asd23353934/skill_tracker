"""
全域修飾鍵狀態查詢（Windows 專屬，ctypes，Qt-free）

倒數小窗開啟滑鼠穿透後，玩家要靠「同時按住 Ctrl+Shift」暫時恢復可互動
（拖曳 / 重置 / 關閉）。此時前景是遊戲、本程式沒有鍵盤焦點，Qt 的
`queryKeyboardModifiers()` 讀的是本執行緒訊息佇列的狀態，不可靠；
`GetAsyncKeyState` 讀的是實體按鍵當下狀態，不受焦點影響。

非 Windows 平台安全 no-op（一律回 False）。
"""

import sys

_IS_WINDOWS = sys.platform == "win32"

VK_SHIFT   = 0x10
VK_CONTROL = 0x11

if _IS_WINDOWS:
    import ctypes

    _user32 = ctypes.windll.user32
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short


def _key_down(vk: int) -> bool:
    """指定虛擬鍵目前是否按住（最高位元 = 按下中）

    Args:
        vk: Windows virtual-key code

    Returns:
        按住中回 True；非 Windows 或查詢失敗回 False
    """
    if not _IS_WINDOWS:
        return False
    try:
        return bool(_user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


def is_ctrl_shift_held() -> bool:
    """Ctrl 與 Shift 是否同時按住（左右鍵皆可）

    單按其中一個不算 —— 楓之谷預設 Ctrl 是攻擊、Shift 常綁技能，
    兩鍵同時按住在戰鬥中幾乎不會發生，不會誤觸。

    Returns:
        兩鍵同時按住回 True，否則 False
    """
    return _key_down(VK_CONTROL) and _key_down(VK_SHIFT)
