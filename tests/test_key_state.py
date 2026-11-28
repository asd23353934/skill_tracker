"""key_state.is_ctrl_shift_held — Ctrl 與 Shift 必須同時按住才算"""

import pytest

from src.infrastructure import key_state


@pytest.mark.parametrize("ctrl, shift, expected", [
    (False, False, False),
    (True, False, False),    # 只按 Ctrl 不解除
    (False, True, False),
    (True, True, True),
])
def test_is_ctrl_shift_held(monkeypatch, ctrl, shift, expected):
    pressed = {key_state.VK_CONTROL: ctrl, key_state.VK_SHIFT: shift}
    monkeypatch.setattr(key_state, "_key_down", lambda vk: pressed[vk])
    assert key_state.is_ctrl_shift_held() is expected


def test_non_windows_is_noop(monkeypatch):
    monkeypatch.setattr(key_state, "_IS_WINDOWS", False)
    assert key_state._key_down(key_state.VK_CONTROL) is False
