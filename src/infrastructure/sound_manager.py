"""
音效管理模組
處理音效的載入與播放，支援 .wav 與 .mp3 格式
WAV 使用 winsound (Windows 內建) 播放
MP3 使用 Windows MCI (winmm.dll) 播放
不依賴 pygame
"""

import os
import re
import wave
import struct
import math
import threading
import ctypes
import logging
from src.infrastructure.helpers import user_data_path
from src.infrastructure.tts import generate_tts_batch

logger = logging.getLogger(__name__)

try:
    import winsound
    HAS_WINSOUND = True
except ImportError:
    HAS_WINSOUND = False


# Windows MCI 播放器（支援 mp3）
_winmm = None
try:
    _winmm = ctypes.windll.winmm
except Exception:
    pass

# MCI 播放鎖（同一時間只能有一個 MCI 播放，避免 alias 衝突）
_mci_lock = threading.Lock()
_mci_counter = 0


def _apply_wave_volume(volume):
    """設定行程層級的 WAV 輸出音量（0.0 - 1.0，左右聲道相同）"""
    if _winmm is None:
        return
    try:
        word = int(volume * 0xFFFF) & 0xFFFF
        _winmm.waveOutSetVolume(0, (word << 16) | word)
    except Exception:
        pass


def _mci_send(command):
    """發送 MCI 指令

    Args:
        command: MCI 指令字串

    Returns:
        int: 錯誤碼（0 表示成功）
    """
    if _winmm is None:
        return -1
    buf = ctypes.create_unicode_buffer(256)
    err = _winmm.mciSendStringW(command, buf, 255, 0)
    return err


def _play_mp3_blocking(filepath, volume=1.0):
    """使用 MCI 播放 MP3（阻塞直到結束）

    Args:
        filepath: MP3 檔案完整路徑
        volume: 音量 (0.0 - 1.0)
    """
    global _mci_counter
    with _mci_lock:
        _mci_counter += 1
        alias = f"snd{_mci_counter}"

    try:
        # 剝除可能破壞 MCI 指令的字元（雙引號、換行），避免指令注入
        escaped = filepath.translate({ord('"'): None, ord('\r'): None, ord('\n'): None})
        _mci_send(f'open "{escaped}" type mpegvideo alias {alias}')
        _mci_send(f'setaudio {alias} volume to {int(volume * 1000)}')
        _mci_send(f'play {alias} wait')
        _mci_send(f'close {alias}')
    except Exception:
        try:
            _mci_send(f'close {alias}')
        except Exception:
            pass


# 內建音效定義：(名稱, 頻率列表, 每段持續ms)
# 使用 (0, ms) 表示靜音間隔，讓多聲音效有明確的斷點
BUILTIN_SOUNDS = {
    "chime_up.wav": {
        "label": "上行提示音",
        "tones": [(523, 100), (0, 30), (659, 100), (0, 30), (784, 160)],
    },
    "chime_down.wav": {
        "label": "下行提示音",
        "tones": [(784, 100), (0, 30), (659, 100), (0, 30), (523, 160)],
    },
    "ding.wav": {
        "label": "叮咚",
        "tones": [(1047, 120), (0, 60), (784, 200)],
    },
    "alert_double.wav": {
        "label": "雙響提示",
        "tones": [(880, 100), (0, 80), (880, 100)],
    },
    "alert_urgent.wav": {
        "label": "緊急提示",
        "tones": [(988, 80), (0, 40), (988, 80), (0, 40), (988, 80)],
    },
    "soft_bell.wav": {
        "label": "柔和鈴聲",
        "tones": [(660, 250)],
    },
    "notify_bright.wav": {
        "label": "明亮通知",
        "tones": [(880, 80), (0, 40), (1109, 80), (0, 40), (1319, 140)],
    },
    "complete.wav": {
        "label": "完成提示",
        "tones": [(523, 80), (0, 30), (659, 80), (0, 30), (784, 80), (0, 30), (1047, 200)],
    },
}


def _generate_wav(filepath, tones, sample_rate=44100, volume=0.5):
    """使用 wave 模組產生標準 WAV 檔案

    Args:
        filepath: 輸出路徑
        tones: [(freq_hz, duration_ms), ...]
        sample_rate: 取樣率
        volume: 音量 (0-1)
    """
    samples = []
    for freq, dur_ms in tones:
        n_samples = int(sample_rate * dur_ms / 1000)
        if freq == 0:
            samples.extend([0] * n_samples)
            continue
        for i in range(n_samples):
            t = i / sample_rate
            val = volume * math.sin(2 * math.pi * freq * t)
            # 淡入淡出避免爆音
            fade_samples = min(int(sample_rate * 0.01), n_samples // 4)
            if fade_samples > 0:
                if i < fade_samples:
                    val *= i / fade_samples
                elif i > n_samples - fade_samples:
                    val *= (n_samples - i) / fade_samples
            samples.append(int(val * 32767))

    # 使用 wave 模組寫入標準格式 WAV（16-bit mono）
    n_channels = 1
    sample_width = 2  # 16-bit
    with wave.open(filepath, "wb") as wf:
        wf.setnchannels(n_channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        raw = b""
        for s in samples:
            clamped = max(-32768, min(32767, s))
            raw += struct.pack("<h", clamped)
        wf.writeframes(raw)


class SoundManager:
    """音效管理器"""

    def __init__(self):
        """初始化音效管理器"""
        self.sounds_dir = user_data_path("sounds")
        self.volume = 1.0
        # 正在背景生成的 TTS 檔名（避免同一檔被兩個 PowerShell 同時寫）
        self._tts_lock = threading.Lock()
        self._tts_inflight: set[str] = set()

        # 確保音效目錄存在
        if not os.path.exists(self.sounds_dir):
            try:
                os.makedirs(self.sounds_dir, exist_ok=True)
            except Exception:
                pass

        # 產生內建音效
        self._ensure_builtin_sounds()

    def _ensure_builtin_sounds(self):
        """確保內建音效檔案存在，版本更新時重新產生"""
        # 版本標記：若音效格式有更新則遞增此數字
        _SOUND_VERSION = 7   # v7：內建音振幅 0.5 → 0.95（更大聲）
        version_file = os.path.join(self.sounds_dir, ".builtin_version")

        # 讀取已安裝版本
        current_version = 0
        if os.path.exists(version_file):
            try:
                with open(version_file, "r") as f:
                    current_version = int(f.read().strip())
            except Exception:
                pass

        need_regen = current_version < _SOUND_VERSION

        if need_regen:
            # 清理舊版內建音效檔案
            _OLD_BUILTIN_FILES = ["beep_1.wav", "beep_2.wav", "beep_3.wav"]
            for old_file in _OLD_BUILTIN_FILES:
                old_path = os.path.join(self.sounds_dir, old_file)
                if os.path.exists(old_path):
                    try:
                        os.remove(old_path)
                    except Exception:
                        pass

        for filename, info in BUILTIN_SOUNDS.items():
            filepath = os.path.join(self.sounds_dir, filename)
            if need_regen or not os.path.exists(filepath):
                try:
                    _generate_wav(filepath, info["tones"], volume=0.95)
                except Exception:
                    pass

        # 寫入版本標記
        if need_regen:
            try:
                with open(version_file, "w") as f:
                    f.write(str(_SOUND_VERSION))
            except Exception:
                pass

    # 舊音效 → 新音效的遷移映射
    _MIGRATION_MAP = {
        "beep_1.wav": "soft_bell.wav",
        "beep_2.wav": "alert_double.wav",
        "beep_3.wav": "alert_urgent.wav",
    }

    def migrate_sound_filename(self, filename):
        """將已刪除的舊音效檔名遷移為新音效

        Args:
            filename: 原始音效檔名

        Returns:
            遷移後的檔名（若無需遷移則原樣返回）
        """
        if filename in self._MIGRATION_MAP:
            return self._MIGRATION_MAP[filename]
        return filename

    def list_sounds(self):
        """列出所有可用的音效檔案（cache 在 self._sounds_cache，import_sound 後失效）。"""
        cache = getattr(self, "_sounds_cache", None)
        if cache is not None:
            return cache
        if not os.path.exists(self.sounds_dir):
            self._sounds_cache = []
            return self._sounds_cache
        self._sounds_cache = sorted([
            f for f in os.listdir(self.sounds_dir)
            if f.lower().endswith(('.wav', '.mp3'))
        ])
        return self._sounds_cache

    def _invalidate_sounds_cache(self):
        self._sounds_cache = None

    def get_sound_label(self, filename):
        """取得音效的顯示名稱

        Args:
            filename: 檔案名稱

        Returns:
            顯示用名稱（內建音效回傳中文名，自訂音效回傳檔名）
        """
        if filename in BUILTIN_SOUNDS:
            return BUILTIN_SOUNDS[filename]["label"]
        return filename

    def set_volume(self, volume):
        """設定音量

        Args:
            volume: 音量 (0.0 - 1.0)
        """
        self.volume = max(0.0, min(1.0, float(volume)))

    def _play_async(self, filepath):
        """在背景執行緒播放音效（非阻塞，自動判斷 WAV / MP3）

        Args:
            filepath: 音效檔案完整路徑
        """
        is_mp3 = filepath.lower().endswith('.mp3')
        vol = self.volume

        def _worker():
            try:
                if is_mp3:
                    _play_mp3_blocking(filepath, volume=vol)
                elif HAS_WINSOUND:
                    _apply_wave_volume(vol)
                    winsound.PlaySound(filepath, winsound.SND_FILENAME)
            except Exception:
                pass

        t = threading.Thread(target=_worker, daemon=True)
        t.start()

    def play(self, filename):
        """播放指定音效

        TTS 檔（tts_{文字}.wav）缺檔時會先背景生成再播放 —— 自訂語音剛設定、
        或配置檔帶到新電腦時，第一次播放會晚約一兩秒，之後就直接播。

        Args:
            filename: 音效檔案名稱 (在 sounds/ 目錄下)
        """
        if not filename:
            return

        filepath = os.path.join(self.sounds_dir, filename)
        if os.path.exists(filepath):
            self._play_async(filepath)
            return

        text = self.tts_text_from_filename(filename)
        if text:
            self.ensure_tts([text], on_done=lambda: self._play_if_exists(filepath))

    def play_alert(self, filename):
        """播放提前提示音效（行為同 play）

        Args:
            filename: 音效檔案名稱
        """
        self.play(filename)

    def _play_if_exists(self, filepath):
        if os.path.exists(filepath):
            self._play_async(filepath)

    def import_sound(self, source_path):
        """從外部路徑匯入音效檔案到 sounds/ 目錄

        Args:
            source_path: 來源音效檔案路徑

        Returns:
            str: 匯入後的檔案名稱，失敗時回傳 None
        """
        import shutil

        if not source_path:
            return None

        basename = os.path.basename(source_path)
        if not basename.lower().endswith(('.wav', '.mp3')):
            return None

        dest = os.path.join(self.sounds_dir, basename)

        # 若同名檔案已存在，加入數字後綴
        if os.path.exists(dest):
            name, ext = os.path.splitext(basename)
            counter = 1
            while os.path.exists(dest):
                dest = os.path.join(self.sounds_dir, f"{name}_{counter}{ext}")
                counter += 1
            basename = os.path.basename(dest)

        try:
            shutil.copy2(source_path, dest)
            self._invalidate_sounds_cache()
            return basename
        except Exception:
            return None

    # --------------------------------------------------
    # TTS (文字轉語音) — 由 SkillService 的 boss 預設音效規則對應
    # --------------------------------------------------

    @staticmethod
    def tts_filename(text):
        """TTS WAV 檔名規則：tts_{文字}.wav

        剝除 NTFS 非法字元；空字串回 ""。
        須與 domain/services.py 的 tts_filename_for() 對應。
        """
        cleaned = re.sub(r'[\\/:\*\?"<>\|\r\n]', "", text or "").strip()
        return f"tts_{cleaned}.wav" if cleaned else ""

    @staticmethod
    def tts_text_from_filename(filename):
        """tts_filename 的反向：tts_{文字}.wav → 文字；不是 TTS 檔回 "" """
        if not filename or not filename.startswith("tts_") or not filename.endswith(".wav"):
            return ""
        return filename[len("tts_"):-len(".wav")].strip()

    def ensure_tts(self, texts, on_done=None):
        """確保多段文字的 TTS WAV 存在；缺檔則背景批次生成

        先寫到 .tmp 再改名，生成途中不會被當成完整檔播放；同一檔正在生成時不重複排。
        生成完成後 invalidate sounds cache，UI dropdown 下次重整時看得到新檔。

        Args:
            texts: iterable of str
            on_done: 完成後呼叫（無需生成時立即呼叫；在背景執行緒呼叫，不可直接碰 UI）
        """
        pending = []
        with self._tts_lock:
            for text in texts:
                fname = self.tts_filename(text)
                if not fname or fname in self._tts_inflight:
                    continue
                fpath = os.path.join(self.sounds_dir, fname)
                if not os.path.exists(fpath):
                    pending.append((text, fpath))
                    self._tts_inflight.add(fname)

        if not pending:
            if on_done is not None:
                on_done()
            return

        def _worker():
            try:
                generate_tts_batch([(t, p + ".tmp") for (t, p) in pending])
                for _text, fpath in pending:
                    tmp = fpath + ".tmp"
                    try:
                        if os.path.exists(tmp) and os.path.getsize(tmp) > 0:
                            os.replace(tmp, fpath)
                        elif os.path.exists(tmp):
                            os.remove(tmp)
                    except OSError:
                        logger.exception("TTS 檔改名失敗：%s", fpath)
                self._invalidate_sounds_cache()
            except Exception:
                logger.exception("TTS 背景生成失敗")
            finally:
                with self._tts_lock:
                    for _text, fpath in pending:
                        self._tts_inflight.discard(os.path.basename(fpath))
            if on_done is not None:
                try:
                    on_done()
                except Exception:
                    logger.exception("TTS on_done 失敗")

        threading.Thread(target=_worker, daemon=True).start()
