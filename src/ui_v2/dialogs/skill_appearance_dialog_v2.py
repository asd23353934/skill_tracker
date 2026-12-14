"""
技能外觀設定 dialog — V2

改技能倒數用的圖片與名稱。**全域**：存在 config_user.json 的 settings，
所有配置一起變（名稱與圖示是「這個技能長什麼樣」，不是「這份配置怎麼用它」）。

入口有三個：技能卡圖示上的鉛筆鈕、技能卡的名稱、技能詳細設定裡的「外觀」。

綁定契約
═══════════════════════════════════════════════════════════
建構參數：SkillAppearanceDialogV2(parent, app, skill_id, accent=None)

讀取：
- app.get_skill_appearance(id) → name / icon_path / factory_name /
  factory_icon_path / name_overridden / icon_overridden

寫入（儲存時）：
- app.set_skill_appearance(id, name=..., icon_source=..., reset_icon=...)
  —— 持久化、各層同步、小窗與卡片重繪都在那一支裡面完成

取消：完全不寫入（挑過的圖只存在對話框自己的待套用狀態裡，沒有轉存任何檔案）。
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)
from PySide6.QtCore import Qt

from src.infrastructure.config_manager import ConfigManager
from src.infrastructure.skill_icon_store import FILE_DIALOG_FILTER, is_supported
from src.ui.skill_pixmap_cache import load_pixmap
from src.ui_v2.components import show_toast
from src.ui_v2.dialogs.base_dialog_v2 import BaseDialogV2
from src.ui_v2.theme_v2 import V2Theme as T

PREVIEW_SIZE = 88      # 預覽框邊長；圖等比縮到最長邊 = PREVIEW_SIZE - 12
_BTN_W = 150           # 圖片區兩顆按鈕的寬；不給就會撐滿整欄，和說明文字對不齊


class _IconPreview(QFrame):
    """accent 底色的方框 + 置中圖片（技能卡上的徽章放大版）"""

    def __init__(self, accent: str, parent=None):
        super().__init__(parent)
        self.setFixedSize(PREVIEW_SIZE, PREVIEW_SIZE)
        self.setStyleSheet(
            f"QFrame {{ background: {T.alpha(accent, 38)};"
            f" border-radius: {T.R_MD}px; }}"
        )
        self._lbl = QLabel(self)
        self._lbl.setGeometry(0, 0, PREVIEW_SIZE, PREVIEW_SIZE)
        self._lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl.setStyleSheet("background: transparent; border: none;")

    def set_path(self, path: str | None):
        """載入並顯示圖片；讀不到就顯示「?」占位"""
        pix = load_pixmap(path, PREVIEW_SIZE - 12)
        if pix is None or pix.isNull():
            self._lbl.clear()
            self._lbl.setText("?")
            self._lbl.setStyleSheet(
                f"background: transparent; border: none;"
                f" color: {T.TEXT_DIM}; font-size: 24px;"
            )
            return
        self._lbl.setText("")
        self._lbl.setPixmap(pix)


class SkillAppearanceDialogV2(BaseDialogV2):
    """技能外觀（名稱 + 圖片）設定 —— 所有配置共用"""

    def __init__(self, parent=None, app=None, skill_id: str | None = None,
                 accent: str | None = None):
        self.app = app
        self.skill_id = skill_id
        self._accent = accent or T.ORANGE
        self._state = {}
        if app is not None and skill_id and hasattr(app, "get_skill_appearance"):
            self._state = app.get_skill_appearance(skill_id)

        # 待套用狀態：按下「儲存」之前不碰任何檔案
        self._pending_icon: str | None = None   # 使用者剛挑的來源圖片路徑
        self._reset_icon = False                # 要不要還原成出廠圖示

        title = self._state.get("name") or skill_id or "技能"
        super().__init__(parent, title=f"外觀 — {title}", width=420, height=360)
        self._build_body()
        self._build_footer()

    # --------------------------------------------------
    # 主內容
    # --------------------------------------------------
    def _build_body(self):
        L = self.body_layout()

        L.addWidget(T.make_label(
            "名稱與圖片所有配置共用，改完每份配置都會跟著變。",
            T.FONT_CAPTION,
        ))
        L.addSpacing(T.S_XS)

        # ── 圖片 ──
        L.addWidget(T.make_label("圖片", T.FONT_LABEL))

        icon_row = QHBoxLayout()
        icon_row.setSpacing(T.S_MD)
        self._preview = _IconPreview(self._accent)
        icon_row.addWidget(self._preview, alignment=Qt.AlignmentFlag.AlignTop)

        icon_btns = QVBoxLayout()
        icon_btns.setSpacing(T.S_SM)
        # 「選擇圖片」是這個對話框的主要動作，用一般按鈕（有框看得見）；
        # ghost 在未 hover 時完全透明，當主要動作會找不到
        pick = QPushButton("選擇圖片…")
        pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pick.setFixedSize(_BTN_W, T.BTN_H)
        pick.clicked.connect(self._pick_icon)
        icon_btns.addWidget(pick)

        self._reset_icon_btn = QPushButton("還原原本的圖片")
        self._reset_icon_btn.setProperty("kind", "ghost")
        self._reset_icon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset_icon_btn.setFixedSize(_BTN_W, T.BTN_H)
        self._reset_icon_btn.clicked.connect(self._on_reset_icon)
        icon_btns.addWidget(self._reset_icon_btn)
        icon_btns.addStretch()

        icon_row.addLayout(icon_btns)
        icon_row.addStretch()
        L.addLayout(icon_row)

        # 說明放整列下方（不擠在按鈕欄裡），字長了也不會把按鈕推開
        self._icon_hint = T.make_label("", T.FONT_CAPTION)
        self._icon_hint.setWordWrap(True)
        L.addWidget(self._icon_hint)

        L.addSpacing(T.S_SM)

        # ── 名稱 ──
        L.addWidget(T.make_label("名稱", T.FONT_LABEL))

        name_row = QHBoxLayout()
        name_row.setSpacing(T.S_SM)
        self._name_edit = QLineEdit(self._state.get("name", ""))
        self._name_edit.setMaxLength(ConfigManager.SKILL_NAME_MAX_LEN)
        self._name_edit.setPlaceholderText(self._state.get("factory_name", ""))
        self._name_edit.setFixedHeight(T.BTN_H)
        name_row.addWidget(self._name_edit, 1)

        self._reset_name_btn = QPushButton("還原")
        self._reset_name_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset_name_btn.setFixedHeight(T.BTN_H)
        self._reset_name_btn.setToolTip(
            f"改回原本的「{self._state.get('factory_name', '')}」"
        )
        # 還沒改過就沒東西可還原（與圖片的還原鈕一致）；輸入時即時切換
        self._reset_name_btn.setEnabled(bool(self._state.get("name_overridden")))
        self._reset_name_btn.clicked.connect(self._on_reset_name)
        self._name_edit.textChanged.connect(self._sync_reset_name_enabled)
        name_row.addWidget(self._reset_name_btn)
        L.addLayout(name_row)

        L.addWidget(T.make_label(
            f"倒數小窗的 hover 提示、「念名稱」語音都會跟著改；最多 "
            f"{ConfigManager.SKILL_NAME_MAX_LEN} 個字。",
            T.FONT_CAPTION,
        ))

        L.addStretch()
        self._sync_icon_ui()

    def _build_footer(self):
        F = self.footer_layout()

        cancel = QPushButton("取消")
        cancel.setProperty("kind", "ghost")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setFixedHeight(T.BTN_H)
        cancel.clicked.connect(self.reject)
        F.addWidget(cancel)

        save = QPushButton("儲存")
        save.setProperty("kind", "primary")
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.setFixedHeight(T.BTN_H)
        save.clicked.connect(self._on_save)
        F.addWidget(save)

    # --------------------------------------------------
    # 名稱
    # --------------------------------------------------
    def _on_reset_name(self):
        self._name_edit.setText(self._state.get("factory_name", ""))

    def _sync_reset_name_enabled(self):
        """輸入框內容 == 出廠名稱時「還原」沒事可做"""
        self._reset_name_btn.setEnabled(
            self._name_edit.text().strip() != self._state.get("factory_name", "")
        )

    # --------------------------------------------------
    # 圖片
    # --------------------------------------------------
    def _sync_icon_ui(self):
        """依待套用狀態更新預覽、提示文字與「還原」鈕的可用性"""
        if self._pending_icon:
            self._preview.set_path(self._pending_icon)
            self._icon_hint.setText("已選好新圖片，按「儲存」才會套用。")
            self._reset_icon_btn.setEnabled(True)
            return
        if self._reset_icon:
            self._preview.set_path(self._state.get("factory_icon_path"))
            self._icon_hint.setText("會改回原本的圖片，按「儲存」才會套用。")
            self._reset_icon_btn.setEnabled(False)
            return
        self._preview.set_path(self._state.get("icon_path"))
        custom = bool(self._state.get("icon_overridden"))
        self._icon_hint.setText("目前是自訂圖片。" if custom else "目前是原本的圖片。")
        self._reset_icon_btn.setEnabled(custom)

    def _pick_icon(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "選擇技能圖片", "", FILE_DIALOG_FILTER
        )
        if not path:
            return
        if not is_supported(path):
            show_toast(self.app, "不支援的圖片格式", "error")
            return
        # 先用預覽驗一次解不解得開，免得按了儲存才發現是改過副檔名的檔案
        if load_pixmap(path, PREVIEW_SIZE) is None:
            show_toast(self.app, "這個檔案讀不出圖片", "error")
            return
        self._pending_icon = path
        self._reset_icon = False
        self._sync_icon_ui()

    def _on_reset_icon(self):
        if self._pending_icon:
            # 剛挑的圖還沒套用 → 先退回「目前的樣子」，再按一次才是還原出廠
            self._pending_icon = None
        else:
            self._reset_icon = True
        self._sync_icon_ui()

    # --------------------------------------------------
    # 儲存
    # --------------------------------------------------
    def _on_save(self):
        app = self.app
        sid = self.skill_id
        if app is None or not sid or not hasattr(app, "set_skill_appearance"):
            self.accept()
            return

        ok = app.set_skill_appearance(
            sid,
            name=self._name_edit.text(),
            icon_source=self._pending_icon,
            reset_icon=self._reset_icon,
        )
        if not ok:
            show_toast(app, "圖片轉存失敗，名稱已更新", "error")
        else:
            show_toast(app, "已更新技能外觀（所有配置）", "success")
        self.accept()
