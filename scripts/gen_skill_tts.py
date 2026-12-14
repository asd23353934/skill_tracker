"""
補齊出廠該帶的技能語音（TTS）WAV

對 config.json 內每個技能與道具，確保 sounds/ 底下有「名稱」與「名稱準備」
兩個 TTS 檔（檔名規則見 domain/services.py 的 tts_filename_for）。已存在且
大小合理的檔一律跳過，不重生。

為什麼要預先生成：TTS 走 Windows SAPI，需要系統裝有中文語音才唸得出來。
沒裝的機器上 SAPI 不會報錯，而是用預設語音唸中文 —— 產出 46 bytes、0.00 秒
的空 WAV。發布時帶上預先生成的檔，是那些使用者唯一聽得到語音的途徑，所以
release 的 ZIP 會帶這份清單（zip_release.factory_tts_filenames 決定帶哪些）。

反過來說，**這支腳本必須在裝有中文語音的機器上跑**，否則補出來的全是空檔，
比缺檔更糟（缺檔時使用者端會用自己的語音重生，空檔則永遠靜音）。腳本會檢查
產出大小，發現空檔就刪掉並報錯。

執行：
    python scripts/gen_skill_tts.py          # 只補缺的
    python scripts/gen_skill_tts.py --force  # 全部重生（換語音／調語速後用）
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.domain.services import tts_filename_for  # noqa: E402
from src.infrastructure.tts import generate_tts_batch  # noqa: E402

SOUNDS = ROOT / "sounds"
CONFIG = ROOT / "config.json"

# 低於這個大小視為「沒唸出東西」的空檔（與 zip_release._TTS_MIN_BYTES 同義）
MIN_BYTES = 2048
# 一批送進 PowerShell 的筆數；整批共用一次 SAPI 啟動成本
BATCH = 50


def wanted_texts() -> list[str]:
    """出廠該帶的 TTS 文字清單（技能／道具名稱，各配一個「準備」版）"""
    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)

    names = [s.get("name", "") for s in cfg.get("skills", [])]
    names += [i.get("name", "") for i in cfg.get("items", [])]

    texts: list[str] = []
    seen: set[str] = set()
    for name in names:
        if not name:
            continue
        for text in (name, f"{name}準備"):
            fname = tts_filename_for(text)
            if fname and fname not in seen:
                seen.add(fname)
                texts.append(text)
    return texts


def main() -> int:
    force = "--force" in sys.argv
    SOUNDS.mkdir(exist_ok=True)

    texts = wanted_texts()
    pending = []
    skipped = 0
    for text in texts:
        target = SOUNDS / tts_filename_for(text)
        if target.exists() and target.stat().st_size >= MIN_BYTES and not force:
            skipped += 1
            continue
        pending.append((text, target))

    print(f"出廠 TTS 清單 {len(texts)} 個 — 待生成 {len(pending)}，已有 {skipped}")
    if not pending:
        print("DONE — 全部齊全。")
        return 0

    made, empty = 0, []
    for i in range(0, len(pending), BATCH):
        chunk = pending[i:i + BATCH]
        generate_tts_batch([(t, str(p)) for t, p in chunk])
        for _text, path in chunk:
            if not path.exists():
                continue
            if path.stat().st_size < MIN_BYTES:
                empty.append(path)
                path.unlink()
            else:
                made += 1
        print(f"  {min(i + BATCH, len(pending))}/{len(pending)}...")

    print(f"DONE — {made} generated, {skipped} skipped.")

    if empty:
        print()
        print(f"❌ 有 {len(empty)} 個檔唸不出聲音（< {MIN_BYTES} bytes），已刪除。")
        print("   這台機器多半沒有裝中文語音（SAPI 會靜默退回預設語音）。")
        print("   確認方式：")
        print("     powershell -NoProfile -Command \"Add-Type -AssemblyName "
              "System.Speech; (New-Object System.Speech.Synthesis."
              "SpeechSynthesizer).GetInstalledVoices() | ForEach-Object "
              "{ $_.VoiceInfo.Culture.Name }\"")
        print("   清單裡要有 zh-TW 或 zh-CN，否則請先安裝中文語音套件再跑一次。")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
