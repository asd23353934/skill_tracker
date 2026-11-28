"""測 WindowManager 的固定位置排列 —— 有設定的技能／怪物各佔一格，不隨按鍵先後跳動"""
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


def test_position_does_not_depend_on_trigger_order(wm):
    """先按誰都一樣：同一個技能永遠在同一格"""
    _open(wm, "arrow")
    first = _pos(wm, "arrow")
    _open(wm, "bless")
    assert _pos(wm, "arrow") == first
    # 第 3 格（index 2）：col 2 → x = 1000 - 2 * (50 + H_GAP)
    assert first == (1000 - 2 * (50 + wm.H_GAP), 800)
    assert _pos(wm, "bless") == (1000 - 1 * (50 + wm.H_GAP), 800)


def test_closing_other_window_does_not_shift(wm):
    """別的小窗關掉後不往前遞補"""
    for wid in ("maple", "bless", "arrow"):
        _open(wm, wid)
    wm.reposition_all()
    before = wm.active_windows["arrow"].pos
    del wm.active_windows["bless"]
    wm.window_order.remove("bless")
    wm.reposition_all()
    assert wm.active_windows["arrow"].pos == before


def test_unslotted_windows_follow_all_slots(wm):
    """沒有固定位置的（點圖示試倒數）接在所有固定位置後面，彼此依出現先後"""
    _open(wm, "heal")
    _open(wm, "zakum")
    slots = len(wm._slot_ids())                     # 6
    idx = wm._layout_indices()
    assert idx["heal"] == slots
    assert idx["zakum"] == slots + 1
    # 超過一排往上疊：index 6 → row 2, col 0
    assert _pos(wm, "heal") == (1000, 800 - 2 * 100)


def test_new_setting_takes_its_slot_and_others_reposition(wm):
    """幫技能設了快捷鍵 → 它取得固定位置，重排後其他小窗移到各自的新格位"""
    _open(wm, "arrow")
    wm.reposition_all()
    assert wm.active_windows["arrow"].pos == _pos(wm, "arrow")
    wm.app.skills["heal"]["hotkey"] = "F3"          # 主教的治癒排在祝福前面
    wm.reposition_all()
    assert wm._slot_ids()[:4] == ["maple", "heal", "bless", "arrow"]
    assert wm.active_windows["arrow"].pos == (1000, 800 - 100)   # index 3 → 第二排
