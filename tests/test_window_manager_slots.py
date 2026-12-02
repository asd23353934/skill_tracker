"""測 WindowManager 的小窗排列 —— 依技能頁順序緊密排列，不隨按鍵先後跳動、關閉後往前補位"""
import os

# _row_stride 會延遲匯入 SkillWindow（PySide6），不需要真的建視窗
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from src.ui.window_manager import WindowManager


class _FakeSkillManager:
    def __init__(self, skills: dict[str, dict]):
        self._skills = skills

    def get_skill(self, sid):
        return self._skills.get(sid)

    def get_categories(self, category):
        result: dict[str, list[str]] = {}
        for sid, meta in self._skills.items():
            if meta["category"] == category:
                result.setdefault(meta["subcategory"], []).append(sid)
        return result


class _FakeApp:
    """WindowManager 定位會讀到的最小介面"""

    def __init__(self):
        # 插入順序 = config.json 順序；玩家分組會依 PLAYER_GROUP_ORDER 重排（主教在箭神前）
        self.skills = {
            "arrow":  {"category": "player", "subcategory": "箭神", "hotkey": "F2"},
            "heal":   {"category": "player", "subcategory": "主教", "hotkey": ""},
            "bless":  {"category": "player", "subcategory": "主教", "hotkey": "F1"},
            "maple":  {"category": "player", "subcategory": "共通", "hotkey": ""},
            "zakum":  {"category": "boss",   "subcategory": "扎昆", "hotkey": ""},
            "elixir": {"category": "item",   "subcategory": "道具", "hotkey": ""},
        }
        self.skill_manager = _FakeSkillManager(self.skills)
        self.skill_permanent = {"maple": True}
        self.skill_loop = {"elixir": True}
        self.monsters = [
            {"id": "m_hot", "hotkey": "F9", "permanent": False},
            {"id": "m_none", "hotkey": "", "permanent": False},
            {"id": "m_perm", "hotkey": "", "permanent": True},
        ]
        self.skill_start_x = 1000
        self.skill_start_y = 800
        self.window_size = 50

    def get_all_monsters(self):
        return self.monsters


class _FakeWindow:
    def __init__(self):
        self.pos = None

    def update_position(self, x, y):
        self.pos = (x, y)


@pytest.fixture
def wm():
    m = WindowManager(_FakeApp())
    m.MAX_PER_ROW = 3
    m._row_stride = lambda: 100        # 不依賴 SkillWindow 的實際高度
    return m


def _open(wm, wid):
    """模擬小窗出現（與 trigger_skill / create_permanent_window 相同的登錄順序）"""
    wm.window_order.append(wid)
    wm.active_windows[wid] = _FakeWindow()


def _pos(wm, wid):
    return wm._calculate_position(wid)


def test_slot_order_follows_skill_page(wm):
    """技能頁順序（共通 → 主教 → 箭神 → BOSS → 道具）→ 怪物；沒設定的不佔位置"""
    assert wm._slot_ids() == ["maple", "bless", "arrow", "elixir", "m_hot", "m_perm"]


def test_order_does_not_depend_on_trigger_order(wm):
    """先按誰都一樣：相對順序依技能頁，不依按鍵先後"""
    _open(wm, "arrow")
    assert _pos(wm, "arrow") == (1000, 800)          # 只有它 → 第一格
    _open(wm, "bless")
    wm.reposition_all()
    # 主教（祝福）排在箭神前 → 祝福第一格、箭神被往後推
    assert wm.active_windows["bless"].pos == (1000, 800)
    assert wm.active_windows["arrow"].pos == (1000 - (50 + wm.H_GAP), 800)


def test_closing_window_fills_forward(wm):
    """中間的小窗關掉後，後面的往前補位"""
    for wid in ("maple", "bless", "arrow"):
        _open(wm, wid)
    wm.reposition_all()
    assert wm.active_windows["arrow"].pos == (1000 - 2 * (50 + wm.H_GAP), 800)
    del wm.active_windows["bless"]
    wm.window_order.remove("bless")
    wm.reposition_all()
    assert wm.active_windows["arrow"].pos == (1000 - (50 + wm.H_GAP), 800)


def test_unslotted_windows_follow_slotted(wm):
    """沒有排序位置的（點圖示試倒數）接在有排序的後面，彼此依出現先後"""
    _open(wm, "heal")
    _open(wm, "zakum")
    _open(wm, "arrow")
    idx = wm._layout_indices()
    assert idx == {"arrow": 0, "heal": 1, "zakum": 2}


def test_wraps_to_next_row(wm):
    """超過一排往上疊"""
    for wid in ("maple", "bless", "arrow", "elixir"):
        _open(wm, wid)
    wm.reposition_all()
    assert wm.active_windows["elixir"].pos == (1000, 800 - 100)   # index 3 → 第二排


def test_new_setting_reorders(wm):
    """幫技能設了快捷鍵 → 它取得排序位置，重排後依新順序"""
    _open(wm, "arrow")
    _open(wm, "heal")
    wm.reposition_all()
    assert wm.active_windows["heal"].pos == (1000 - (50 + wm.H_GAP), 800)
    wm.app.skills["heal"]["hotkey"] = "F3"          # 主教排在箭神前
    wm.reposition_all()
    assert wm.active_windows["heal"].pos == (1000, 800)
    assert wm.active_windows["arrow"].pos == (1000 - (50 + wm.H_GAP), 800)


def test_failed_window_does_not_leave_gap(wm):
    """建立失敗留在 window_order 但沒登記的 id 不佔位置"""
    wm.window_order.append("maple")                  # 沒進 active_windows
    _open(wm, "arrow")
    assert wm._layout_indices() == {"arrow": 0}


def test_slot_order_uses_app_sections_when_available(wm):
    """app 有 get_skill_sections（含拖曳排序）時，小窗順序跟它走"""
    from src.domain.job_groups import apply_custom_order, sort_sections

    def get_sections(category):
        sections = sort_sections(
            category, list(wm.app.skill_manager.get_categories(category).items()))
        return apply_custom_order(category, sections,
                                  {"player": ["箭神", "主教", "共通"]}, {})

    wm.app.get_skill_sections = get_sections
    assert wm._slot_ids()[:3] == ["arrow", "bless", "maple"]
