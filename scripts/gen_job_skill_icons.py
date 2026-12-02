"""
產生技能／道具 placeholder 圖示（generic geometric，非遊戲版權圖）

對 config.json 內每個 player 技能與 item 道具，若 images/<icon> 不存在，產生
32×32 圓角方塊：底色依職業分組（subcategory），中央畫技能名第一個字
（系統字型微軟正黑體粗體；找不到時退回 Pillow 預設字型）。

已存在的圖檔一律不覆蓋（可能是使用者換上的遊戲精確圖）；傳 --force 才覆蓋
本腳本負責的技能（見 _is_owned）。

執行：
    python scripts/gen_job_skill_icons.py
    python scripts/gen_job_skill_icons.py --force
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "images"
SIZE = 32
FONT_CANDIDATES = (
    r"C:\Windows\Fonts\msjhbd.ttc",
    r"C:\Windows\Fonts\msjh.ttc",
)

# 職業分組底色（劍士暖色、法師紫藍、弓箭手綠、盜賊灰紫、海盜藍、皇家金）
GROUP_COLORS = {
    "共通": "#E67E22",
    "英雄": "#C0392B", "聖騎士": "#D4A017", "黑騎士": "#5D2E46",
    "法師共通": "#6C5CE7", "火毒": "#D35400", "冰雷": "#2E86DE", "主教": "#F5B041",
    "弓箭手共通": "#27AE60", "箭神": "#1E8449", "神射手": "#16A085",
    "盜賊共通": "#5B4E77", "夜使者": "#34495E", "暗影神偷": "#4A235A",
    "拳霸": "#2471A3", "槍神": "#1A5276",
    "皇家共通": "#B7950B", "聖魂劍士": "#E59866", "烈焰巫師": "#E74C3C",
    "破風使者": "#2ECC71", "暗夜行者": "#273746", "閃雷悍將": "#2980B9",
}
ITEM_COLOR    = "#1F8A70"      # 道具欄（無職業分組）
DEFAULT_COLOR = "#7F8C8D"


def _load_font(size: int):
    """載入 CJK 字型；都找不到時退回 Pillow 預設字型"""
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _is_owned(skill_id: str) -> bool:
    """本腳本產生的技能 id 形如「<職業分組 / 盜賊 / 皇家>-<技能名>」"""
    prefix, sep, _ = skill_id.partition("-")
    return bool(sep) and (prefix in GROUP_COLORS or prefix in ("盜賊", "皇家"))


def make_icon(text: str, color: str, font) -> Image.Image:
    """圓角色塊 + 白色單字"""
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, SIZE - 1, SIZE - 1), radius=7, fill=color)
    d.rounded_rectangle((2, 2, SIZE - 3, SIZE - 3), radius=6,
                        outline=(255, 255, 255, 90), width=1)
    d.text((SIZE / 2, SIZE / 2 + 1), text, fill="#FFFFFF", font=font, anchor="mm")
    return img


def main():
    """主入口：補齊缺少的 player 技能 / item 道具 placeholder 圖示"""
    force = "--force" in sys.argv
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    font = _load_font(20)
    made = skipped = 0
    entries = [s for s in cfg["skills"] if s.get("category") == "player"]
    entries += [s for s in cfg.get("items", []) if s.get("category") == "item"]
    for s in entries:
        sub = s.get("subcategory", "")
        sid = s["id"]
        colour = ITEM_COLOR if s.get("category") == "item" else GROUP_COLORS.get(
            sub, DEFAULT_COLOR)
        target = OUT / s["icon"]
        if target.exists() and not (force and _is_owned(sid)):
            skipped += 1
            continue
        make_icon(s["name"][:1], colour, font).save(target)
        print(f"  {target.name} saved")
        made += 1
    print(f"DONE — {made} generated, {skipped} skipped (already exist).")


if __name__ == "__main__":
    main()
