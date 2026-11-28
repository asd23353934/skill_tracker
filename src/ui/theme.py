"""
共用主題常量 AppTheme
浮動技能視窗、HotkeyManager、AppCoreMixin 等 V1/V2 共用層使用的顏色與動畫 factory。
V2 頁面樣式請用 src/ui_v2/theme_v2.py 的 V2Theme。
"""

from PySide6.QtCore import QPropertyAnimation, QEasingCurve


class AppTheme:
    """共用主題常量"""

    # ===== 背景 =====
    BG_SECONDARY  = "#0d1117"       # 次要容器
    BG_TERTIARY   = "#1a2130"       # 控件 / 分隔底色

    # ===== 金色 =====
    GOLD_MUTED   = "#8b7435"        # 柔和金（按鈕邊框）

    # ===== 強調色（功能性色彩）=====
    ACCENT_BLUE         = "#3b82f6"
    ACCENT_GREEN        = "#10b981"
    ACCENT_YELLOW       = "#fbbf24"
    ACCENT_YELLOW_HOVER = "#e5a800"
    ACCENT_RED          = "#ef4444"
    ACCENT_RED_HOVER    = "#dc2626"
    ACCENT_ORANGE       = "#fb923c"

    # ===== 文字色 =====
    TEXT_PRIMARY   = "#f1f5f9"
    TEXT_SECONDARY = "#94a3b8"

    # ===== 倒數遮罩（SkillWindow PIL 合成用）=====
    OVERLAY_COLOR = (0, 0, 0, 140)

    @staticmethod
    def make_anim(
        target,
        prop: bytes,
        start,
        end,
        duration: int = 180,
        easing=QEasingCurve.Type.OutCubic,
        parent=None,
    ) -> QPropertyAnimation:
        """建立 QPropertyAnimation 物件（共用 factory）

        Args:
            target:   動畫目標（QObject）
            prop:     屬性名稱 (bytes，例 b"opacity")
            start:    起始值
            end:      結束值
            duration: 動畫時長（毫秒）
            easing:   緩動曲線
            parent:   動畫擁有者（預設用 target，方便生命週期跟隨）

        Returns:
            已設定完畢但尚未 start 的 QPropertyAnimation
        """
        anim = QPropertyAnimation(target, prop, parent or target)
        anim.setDuration(duration)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(easing)
        return anim
