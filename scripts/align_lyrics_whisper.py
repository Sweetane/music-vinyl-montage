#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
语音级精准歌词对轴脚本（faster-whisper + rapidfuzz）

用法示例:
  E:\antigravity\venvs\mv-montage\Scripts\python.exe align_lyrics_whisper.py --ranks 1,7,10,14,15,17,18,21,23,26,33,35,48
  E:\antigravity\venvs\mv-montage\Scripts\python.exe align_lyrics_whisper.py --ranks 1 --model small
"""

import argparse
import json
import math
import os
import re
import statistics
import subprocess
import sys
import unicodedata
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from rapidfuzz import fuzz

CATALOG_PATH = Path("songs_catalog.json")
TMP_ROOT = Path("_cache")
WAV_DIR = TMP_ROOT / "align_wav"
LRC_DIR = TMP_ROOT / "lyrics"
OUT_DIR = TMP_ROOT / "aligned_lyrics"

META_KEYWORDS = [
    "作词", "作曲", "编曲", "制作人", "混音", "母带", "录音", "和声", "吉他", "贝斯", "鼓",
    "监制", "出品", "发行", "词：", "曲：", "词:", "曲:", "Lyricist", "Composer",
    "Arranger", "Producer", "流行歌曲创作大赛", "版权", "未经许可", "OP:", "SP:",
]

HALLUCINATION_PATTERNS = [
    "字幕by", "字幕組", "字幕组", "索兰娅", "字幕をご覧", "ご視聴ありがとう",
    "请不吝点赞", "点赞订阅", "感谢观看", "感谢收看", "訂閱", "订阅",
    "thank you for watching", "thanks for watching", "subtitles by", "amara.org",
    "mbc뉴스", "시청해주셔서",
]

# 常见繁简字符映射（成对构造，避免长度错位）
_TRAD_SIMP_PAIRS = (
    "這这個个們们來来時时國国學学愛爱聽听說说見见開开關关點点長长門门問问間间題题頭头發发後后裏里裡里"
    "動动車车書书電电畫画話话語语讀读寫写買买賣卖馬马鳥鸟魚鱼風风雲云夢梦無无為为與与從从對对會会過过"
    "還还進进讓让給给經经結结線线總总網网紅红藍蓝綠绿黃黄聲声樂乐詞词歡欢傷伤淚泪臉脸戀恋懷怀遠远對对"
    "前後後內内舊旧壞坏真假虛虚實实輕轻熱热乾干濕湿濁浊剛刚強强勝胜負负敗败興兴離离驚惊憂忧憶忆記记"
    "歷历歲岁飛飞駐驻視视覺觉觸触擁拥親亲默孤獨独寂寞喧囂嚣靜静溫温堅坚猶犹豫脆勇絕绝癡痴鍾钟"
)
TRAD_TO_SIMP = str.maketrans(
    {_TRAD_SIMP_PAIRS[i]: _TRAD_SIMP_PAIRS[i + 1] for i in range(0, len(_TRAD_SIMP_PAIRS) - 1, 2)}
)


def ensure_proxy_and_cache():
    """确保 HF 缓存指向 E 盘，并配置代理以便首次下载模型。"""
    os.environ.setdefault("HF_HOME", r"E:\antigravity\cache\huggingface")
    os.environ.setdefault("HTTP_PROXY", "http://127.0.0.1:7897")
    os.environ.setdefault("HTTPS_PROXY", "http://127.0.0.1:7897")


def is_meta_line(text: str) -> bool:
    t = text.strip()
    if not t:
        return True
    if any(k.lower() in t.lower() for k in META_KEYWORDS):
        return True
    # 过滤纯括号注释行，如 (2000第十二届...) 或 (Instrumental)
    if re.fullmatch(r"[\(\（\[【].*[\)\）\]】]", t) and len(t) > 10:
        return True
    return False


def parse_lrc(lrc_path: Path) -> Tuple[List[Dict], bool]:
    """
    解析 LRC 文件。
    返回 (entries, has_timestamps)
    每条 entry: {"start": float, "end": float, "text": str}
    若无时间戳，start/end 为 -1.0。
    """
    if not lrc_path.exists():
        return [], False

    raw = lrc_path.read_text(encoding="utf-8", errors="ignore")
    ts_re = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")

    timed_events: List[Tuple[float, str]] = []
    plain_lines: List[str] = []

    for row in raw.splitlines():
        matches = ts_re.findall(row)
        text = ts_re.sub("", row).strip()
        if matches:
            for m, s in matches:
                t = int(m) * 60 + float(s)
                timed_events.append((t, text))
        else:
            if text and not is_meta_line(text) and not re.match(r"^\[[a-zA-Z]+:.*\]$", text):
                plain_lines.append(text)

    if not timed_events:
        entries = [{"start": -1.0, "end": -1.0, "text": txt} for txt in plain_lines]
        return entries, False

    timed_events.sort(key=lambda x: x[0])

    # 合并极近时间戳（<0.15s）的非空双语行，同时保留空行作为停顿截断标记
    merged_events: List[Tuple[float, str]] = []
    for t, txt in timed_events:
        if txt and is_meta_line(txt):
            continue
        if merged_events and abs(merged_events[-1][0] - t) < 0.15:
            prev_t, prev_txt = merged_events[-1]
            if not prev_txt and txt:
                merged_events[-1] = (t, txt)
            elif prev_txt and txt and txt != prev_txt:
                # 同一时间出现翻译行时，保留原文（通常第一行）
                pass
        else:
            merged_events.append((t, txt))

    entries: List[Dict] = []
    for idx, (t, txt) in enumerate(merged_events):
        if not txt:
            continue
        # 找下一个事件（包含空行）作为自然结束边界
        next_t = None
        for j in range(idx + 1, len(merged_events)):
            if merged_events[j][0] > t + 0.25:
                next_t = merged_events[j][0]
                break
        if next_t is not None:
            end_t = min(next_t, t + 9.0)
        else:
            end_t = t + 5.0
        entries.append({"start": round(t, 3), "end": round(end_t, 3), "text": txt})

    return entries, True


def detect_whisper_language(lrc_entries: List[Dict], catalog_lang: str) -> Optional[str]:
    """根据官方 LRC 文本内容精准推断 Whisper 语言代码，避免 catalog 中的 'eu' 或误标导致识别偏差。"""
    sample = " ".join(e["text"] for e in lrc_entries[:30])
    if not sample.strip():
        return catalog_lang if catalog_lang in {"zh", "en", "ja", "ko", "fr", "it", "es", "de"} else None

    # 日语假名检测
    if re.search(r"[\u3040-\u30ff]", sample):
        return "ja"
    # 韩语检测
    if re.search(r"[\uac00-\ud7af]", sample):
        return "ko"
    # 中文汉字检测
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", sample))
    if cjk_count >= max(6, len(sample) * 0.15):
        return "zh"

    low = " " + re.sub(r"[^a-zàâçéèêëîïôûùüÿñæœìòáíóú']+", " ", sample.lower()) + " "
    # 法语特征词
    fr_hits = sum(
        low.count(w)
        for w in [" c'est ", " je ", " tu ", " nous ", " vous ", " mais ", " avec ", " pour ", " dans ", " pas ", " ça ", " plus ", " jamais ", " après ", " les ", " des ", " une ", " est "]
    )
    # 意大利语特征词
    it_hits = sum(
        low.count(w)
        for w in [" che ", " non ", " sono ", " come ", " quando ", " una ", " gli ", " delle ", " siamo ", " anche ", " questo ", " tutto ", " parola ", " notte ", " senza ", " sempre ", " per ", " con "]
    )
    # 西班牙语特征词
    es_hits = sum(
        low.count(w)
        for w in [" que ", " los ", " las ", " para ", " pero ", " como ", " todo ", " cuando ", " por ", " sin ", " una ", " muy "]
    )
    # 英语特征词
    en_hits = sum(
        low.count(w)
        for w in [" the ", " and ", " you ", " that ", " with ", " this ", " have ", " from ", " love ", " your ", " was ", " were ", " into ", " out ", " when "]
    )

    scores = {"fr": fr_hits, "it": it_hits, "es": es_hits, "en": en_hits}
    best_lang, best_score = max(scores.items(), key=lambda x: x[1])
    if best_score >= 3:
        return best_lang
    if catalog_lang in {"zh", "en", "ja", "ko", "fr", "it", "es", "de"}:
        return catalog_lang
    return None


def normalize_text(text: str) -> str:
    """统一文本格式用于模糊匹配（去标点、去音调、繁转简、小写）。"""
    t = text.strip().lower()
    t = t.translate(TRAD_TO_SIMP)
    # 去除拉丁变音符号（é -> e, à -> a），保留中文/假名/英文字母数字
    t = "".join(
        ch for ch in unicodedata.normalize("NFKD", t)
        if not unicodedata.combining(ch)
    )
    t = re.sub(r"[^\w\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def text_similarity(a: str, b: str) -> float:
    """计算两段文本的综合模糊相似度（0~100）。"""
    na = normalize_text(a)
    nb = normalize_text(b)
    if not na or not nb:
        return 0.0
    # 中文/日文去空格比对更准
    has_cjk = bool(re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", na + nb))
    if has_cjk:
        na_c = na.replace(" ", "")
        nb_c = nb.replace(" ", "")
        r1 = fuzz.ratio(na_c, nb_c)
        r2 = fuzz.partial_ratio(na_c, nb_c)
        # 短句惩罚避免单字误命中
        min_len = min(len(na_c), len(nb_c))
        if min_len <= 2:
            return r1 * 0.85
        return 0.55 * r1 + 0.45 * r2
    else:
        r1 = fuzz.ratio(na, nb)
        r2 = fuzz.partial_ratio(na, nb)
        r3 = fuzz.token_set_ratio(na, nb)
        return 0.40 * r1 + 0.30 * r2 + 0.30 * r3


def extract_clip_wav(mv_file: str, clip_start: float, clip_duration: float, wav_path: Path) -> None:
    """用 ffmpeg 提取 [clip_start, clip_start + clip_duration] 16kHz 单声道 WAV。"""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{clip_start:.3f}",
        "-i", str(mv_file),
        "-t", f"{clip_duration:.3f}",
        "-vn", "-ac", "1", "-ar", "16000",
        "-c:a", "pcm_s16le",
        str(wav_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size < 1000:
        raise RuntimeError(f"ffmpeg 提取音频失败 ({mv_file}): {res.stderr.strip()}")


def load_wav_as_float32(wav_path: Path) -> np.ndarray:
    """用标准库 wave 读取 16kHz 单声道 16-bit PCM WAV 为 float32 [-1, 1]，彻底规避 PyAV 版本差异。"""
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return audio


def is_hallucination(text: str) -> bool:
    low = text.strip().lower()
    if not low:
        return True
    return any(p in low for p in HALLUCINATION_PATTERNS)


def build_hotwords(lrc_entries: List[Dict], has_ts: bool, clip_start: float, clip_duration: float) -> Optional[str]:
    """从官方 LRC 提取精简热词，辅助 Whisper 在强伴奏/气声下准确解码。"""
    if not lrc_entries:
        return None
    if has_ts:
        # 优先选取 clip 附近 ±55 秒的歌词（兼容 MV 前奏/Live 偏移）
        near = [
            e["text"] for e in lrc_entries
            if (clip_start - 55.0) <= e["start"] <= (clip_start + clip_duration + 55.0)
        ]
        pool = near if len(near) >= 4 else [e["text"] for e in lrc_entries]
    else:
        pool = [e["text"] for e in lrc_entries]
    # 去重保序并限制总长度约 240 字符
    seen = set()
    parts = []
    total = 0
    for txt in pool:
        if txt in seen:
            continue
        seen.add(txt)
        parts.append(txt)
        total += len(txt) + 1
        if total >= 240:
            break
    hw = " ".join(parts).strip()
    return hw if hw else None


def transcribe_clip(
    model,
    wav_path: Path,
    language: Optional[str],
    clip_duration: float,
    hotwords: Optional[str] = None,
) -> Tuple[List[Dict], str]:
    """用 faster-whisper 识别片段，返回 (segments, detected_lang)。若 VAD 误滤或仅检出幻觉则自动关闭 VAD 重试。"""
    audio_np = load_wav_as_float32(wav_path)

    def _run(use_vad: bool):
        kwargs = dict(
            language=language,
            vad_filter=use_vad,
            vad_parameters=dict(min_silence_duration_ms=250, speech_pad_ms=150) if use_vad else None,
            word_timestamps=True,
            beam_size=5,
            condition_on_previous_text=False,
            no_speech_threshold=0.75 if not use_vad else 0.6,
            repetition_penalty=1.1,
            no_repeat_ngram_size=4,
            compression_ratio_threshold=2.2,
        )
        if hotwords:
            kwargs["hotwords"] = hotwords
        segs_iter, info = model.transcribe(audio_np, **kwargs)
        segs = []
        for s in segs_iter:
            txt = (s.text or "").strip()
            if not txt or is_hallucination(txt):
                continue
            st = max(0.0, float(s.start))
            ed = min(clip_duration, float(s.end))
            if ed - st < 0.15:
                continue
            words = []
            if getattr(s, "words", None):
                for w in s.words:
                    wt = (w.word or "").strip()
                    if wt:
                        words.append({
                            "start": max(0.0, float(w.start)),
                            "end": min(clip_duration, float(w.end)),
                            "word": wt,
                        })
            segs.append({
                "start": round(st, 2),
                "end": round(ed, 2),
                "text": txt,
                "words": words,
            })
        return segs, (info.language or language or "unknown")

    segs_vad, det_lang = _run(use_vad=True)
    vad_speech_dur = sum(s["end"] - s["start"] for s in segs_vad)
    # 若 VAD 误滤导致检出段过少或总时长过短，则关闭 VAD 重试并择优
    if len(segs_vad) <= 1 or vad_speech_dur < min(4.0, clip_duration * 0.25):
        segs_novad, det_lang2 = _run(use_vad=False)
        novad_speech_dur = sum(s["end"] - s["start"] for s in segs_novad)
        if len(segs_novad) > len(segs_vad) or (len(segs_novad) == len(segs_vad) and novad_speech_dur > vad_speech_dur):
            return segs_novad, det_lang2
    return segs_vad, det_lang


def split_long_segments_with_words(segments: List[Dict], lrc_entries: List[Dict]) -> List[Dict]:
    """
    当 Whisper（尤其是关闭 VAD 后）把多句歌词合并成一个长 segment 时，
    利用 word_timestamps + rapidfuzz.fuzz.partial_ratio_alignment
    将长 segment 按官方歌词行精准切分为逐句带实测发声起止时间的 sub-segments。
    """
    if not segments or not lrc_entries:
        return segments

    # 预计算每行官方 LRC 的紧凑规范化串（CJK 去空格，拉丁语保留单空格）
    lrc_norms: List[Tuple[int, str]] = []
    for i, e in enumerate(lrc_entries):
        nt = normalize_text(e["text"])
        if re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", nt):
            nt = nt.replace(" ", "")
        if len(nt) >= 2:
            lrc_norms.append((i, nt))

    out_segs: List[Dict] = []
    for seg in segments:
        words = seg.get("words") or []
        if (seg["end"] - seg["start"]) < 5.0 or len(words) < 3:
            out_segs.append(seg)
            continue

        # 构建字符级时间戳映射表
        has_cjk = bool(re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", seg["text"]))
        chars: List[Tuple[str, float, float]] = []
        for w in words:
            wt = normalize_text(w["word"])
            if has_cjk:
                wt = wt.replace(" ", "")
            if not wt:
                continue
            if not has_cjk and chars:
                chars.append((" ", chars[-1][2], w["start"]))
            n = len(wt)
            w_st, w_ed = w["start"], w["end"]
            step = (w_ed - w_st) / max(1, n)
            for k, ch in enumerate(wt):
                chars.append((ch, w_st + k * step, w_st + (k + 1) * step))

        full_str = "".join(c[0] for c in chars)
        if len(full_str) < 6:
            out_segs.append(seg)
            continue

        # 用 partial_ratio_alignment 寻找所有高分命中的 LRC 行在 full_str 中的区间
        hits: List[Tuple[int, int, int, float]] = []  # (dest_start, dest_end, lrc_idx, score)
        for li, nt in lrc_norms:
            if len(nt) > len(full_str) + 6:
                continue
            aln = fuzz.partial_ratio_alignment(nt, full_str)
            if aln is None:
                continue
            # 要求匹配长度覆盖该 LRC 行的合理比例，避免短子串误击
            span = aln.dest_end - aln.dest_start
            if aln.score >= 68.0 and span >= max(2, int(len(nt) * 0.55)):
                hits.append((aln.dest_start, aln.dest_end, li, float(aln.score)))

        if len(hits) < 2:
            out_segs.append(seg)
            continue

        # 去重并按字符位置贪心挑选不重叠的最高分匹配（同时偏好 LRC 行号连续）
        # 对相同区间（重复副歌）只保留最能与前后行号衔接的那一条
        hits.sort(key=lambda x: (-x[3], -(x[1] - x[0])))
        chosen: List[Tuple[int, int, int, float]] = []
        for h in hits:
            ds, de, li, sc = h
            overlap = False
            for cs, ce, _, _ in chosen:
                inter = min(de, ce) - max(ds, cs)
                if inter > max(1, int(min(de - ds, ce - cs) * 0.35)):
                    overlap = True
                    break
            if not overlap:
                chosen.append(h)

        chosen.sort(key=lambda x: x[0])
        if len(chosen) < 2:
            out_segs.append(seg)
            continue

        for ds, de, li, _ in chosen:
            ds_c = max(0, min(len(chars) - 1, ds))
            de_c = max(ds_c + 1, min(len(chars), de))
            st = round(chars[ds_c][1], 2)
            ed = round(chars[de_c - 1][2], 2)
            if ed - st < 0.2:
                ed = round(min(seg["end"], st + 0.5), 2)
            out_segs.append({
                "start": st,
                "end": ed,
                "text": lrc_entries[li]["text"],
                "words": [],
            })

    return out_segs


def align_with_lrc(
    segments: List[Dict],
    lrc_entries: List[Dict],
    has_timestamps: bool,
    clip_start: float,
    clip_duration: float,
) -> Tuple[str, List[Dict], Dict]:
    """
    核心对齐函数：
    1. 若官方 LRC 带时间戳：
       - 计算所有 (segment, lrc_line) 的高相似度候选对及其时间偏移 offset = seg.start - lrc.start。
       - 聚类寻找最优全局偏移 best_offset（偏向接近理论偏移 -clip_start 且支持句数最多/总分最高）。
       - 计算该簇内匹配对的时间差标准差 std_diff。
       - 当有效匹配 >= 2 且 std_diff < 0.8s 时，采用 `lrc_shifted`（精准平移后的官方 LRC 时间轴）。
    2. 否则采用 `whisper_matched`：
       - 将 Whisper 实测的每一句发声起止时间 `(seg_start, seg_end)` 顺序模糊匹配绑定到官方精准歌词文本。
       - 若某个 Whisper 语音段过长覆盖多句官方歌词，利用词时间戳或字符比例细分。
    返回 (method, aligned_lines, debug_info)
    """
    nominal_offset = -clip_start

    if not lrc_entries:
        # 无官方歌词时，直接返回 Whisper 实测轴
        lines = [
            {"start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"]}
            for s in segments
        ]
        return "whisper_only", lines, {"reason": "no_lrc"}

    # ---- Step 1: 如果 LRC 带时间戳，先尝试计算全局一致偏移 best_offset ----
    best_offset: Optional[float] = None
    cluster_matches: List[Tuple[int, int, float, float]] = []  # (seg_idx, lrc_idx, score, offset)

    if has_timestamps and segments:
        candidates: List[Tuple[int, int, float, float]] = []
        for si, seg in enumerate(segments):
            # 同时尝试单句与相邻两句合并的 LRC 文本（解决 Whisper 一次识别两句的情况）
            for li, lrc in enumerate(lrc_entries):
                sc = text_similarity(seg["text"], lrc["text"])
                if sc >= 48.0:
                    off = seg["start"] - lrc["start"]
                    candidates.append((si, li, sc, off))
                if li + 1 < len(lrc_entries):
                    comb = lrc["text"] + " " + lrc_entries[li + 1]["text"]
                    sc2 = text_similarity(seg["text"], comb)
                    if sc2 >= max(55.0, sc + 8.0):
                        off = seg["start"] - lrc["start"]
                        candidates.append((si, li, sc2, off))

        if candidates:
            # 滑窗聚类（半径 2.2s），找出得分最高的偏移簇
            best_cluster_score = -1.0
            best_center = None
            for _, _, _, c_off in candidates:
                # 同一 segment 只取该簇内最高分的一个 lrc 匹配
                per_seg: Dict[int, Tuple[int, int, float, float]] = {}
                for item in candidates:
                    si, li, sc, off = item
                    if abs(off - c_off) <= 2.2:
                        if si not in per_seg or sc > per_seg[si][2]:
                            per_seg[si] = item
                matched = list(per_seg.values())
                # 校验顺序单调性（lrc_idx 随 seg_idx 非严格递增）
                matched.sort(key=lambda x: x[0])
                mono_bonus = 0.0
                for k in range(1, len(matched)):
                    if matched[k][1] >= matched[k - 1][1]:
                        mono_bonus += 15.0
                # 距离理论偏移 -clip_start 越近给予温和先验加分（消除完全相同副歌在不同段落的歧义）
                dist_penalty = min(40.0, abs(c_off - nominal_offset) * 0.25)
                total_sc = sum(m[2] for m in matched) + mono_bonus - dist_penalty
                if total_sc > best_cluster_score:
                    best_cluster_score = total_sc
                    best_center = c_off
                    cluster_matches = matched

            if cluster_matches and best_center is not None:
                offs = [m[3] for m in cluster_matches]
                best_offset = statistics.median(offs)
                diffs = [o - best_offset for o in offs]
                std_diff = statistics.pstdev(diffs) if len(diffs) >= 2 else 0.0
                max_diff = max(abs(d) for d in diffs) if diffs else 99.0

                # 当 >=2 句高置信匹配且时间差标准差 < 0.8s 时，用精准平移后的 LRC 轴
                avg_sc = sum(m[2] for m in cluster_matches) / len(cluster_matches)
                if len(cluster_matches) >= 2 and std_diff < 0.8 and max_diff < 1.5 and avg_sc >= 55.0:
                    shifted_lines = []
                    for lrc in lrc_entries:
                        st = lrc["start"] + best_offset
                        ed = lrc["end"] + best_offset
                        if ed <= 0.15 or st >= clip_duration - 0.15:
                            continue
                        st_c = max(0.0, round(st, 2))
                        ed_c = min(clip_duration, round(ed, 2))
                        if ed_c - st_c < 0.25:
                            continue
                        shifted_lines.append({
                            "start": st_c,
                            "end": ed_c,
                            "text": lrc["text"],
                        })
                    if shifted_lines:
                        return "lrc_shifted", shifted_lines, {
                            "best_offset": round(best_offset, 3),
                            "nominal_offset": round(nominal_offset, 3),
                            "delta_from_nominal": round(best_offset - nominal_offset, 3),
                            "matched_pairs": len(cluster_matches),
                            "std_diff": round(std_diff, 3),
                            "avg_score": round(avg_sc, 1),
                        }

    # ---- Step 2: Whisper 实测发声时间绑定官方歌词（whisper_matched） ----
    if segments:
        # 确定官方 LRC 搜索范围：如果前面已经找到大致 best_offset，优先锚定在附近；否则全局顺序匹配
        search_indices = list(range(len(lrc_entries)))
        if has_timestamps and best_offset is not None:
            near = [
                i for i, e in enumerate(lrc_entries)
                if -12.0 <= (e["start"] + best_offset) <= clip_duration + 12.0
            ]
            if len(near) >= 2:
                search_indices = near

        aligned: List[Dict] = []
        last_li = search_indices[0] - 1 if search_indices else -1

        for seg in segments:
            # 在单调窗口内搜索最佳单行或双行匹配
            best_sc = -1.0
            best_match = None  # ("single", li) or ("pair", li, li+1)

            # 允许从 last_li + 1 开始向前看（也允许轻微回退 1 行以防重复唱）
            start_pos = max(search_indices[0], last_li)
            cand_indices = [i for i in search_indices if i >= start_pos]
            if not cand_indices:
                cand_indices = search_indices

            for li in cand_indices:
                # 距离惩罚：避免一下跳到很后面
                jump = max(0, li - (last_li + 1)) if last_li >= search_indices[0] else 0
                jump_pen = min(15.0, jump * 1.5) if aligned else 0.0

                sc1 = text_similarity(seg["text"], lrc_entries[li]["text"]) - jump_pen
                if sc1 > best_sc:
                    best_sc = sc1
                    best_match = ("single", li)

                if li + 1 < len(lrc_entries) and (li + 1) in search_indices:
                    comb = lrc_entries[li]["text"] + " " + lrc_entries[li + 1]["text"]
                    sc2 = text_similarity(seg["text"], comb) - jump_pen
                    # 只有当双行明显更匹配且当前语音段足够长时才拆分
                    if sc2 > best_sc + 6.0 and (seg["end"] - seg["start"]) >= 3.2:
                        best_sc = sc2
                        best_match = ("pair", li, li + 1)

            if best_match is not None and best_sc >= 38.0:
                if best_match[0] == "single":
                    li = best_match[1]
                    aligned.append({
                        "start": round(seg["start"], 2),
                        "end": round(seg["end"], 2),
                        "text": lrc_entries[li]["text"],
                    })
                    last_li = li
                else:
                    li1, li2 = best_match[1], best_match[2]
                    t1_txt = lrc_entries[li1]["text"]
                    t2_txt = lrc_entries[li2]["text"]
                    total_len = max(1, len(normalize_text(t1_txt)) + len(normalize_text(t2_txt)))
                    ratio = len(normalize_text(t1_txt)) / total_len
                    mid = round(seg["start"] + (seg["end"] - seg["start"]) * ratio, 2)
                    aligned.append({"start": round(seg["start"], 2), "end": mid, "text": t1_txt})
                    aligned.append({"start": mid, "end": round(seg["end"], 2), "text": t2_txt})
                    last_li = li2
            else:
                # 若全局没命中高分，尝试不限单调的全局最优（防止歌曲结构跳跃）
                g_best_sc = -1.0
                g_best_li = -1
                for li in range(len(lrc_entries)):
                    sc = text_similarity(seg["text"], lrc_entries[li]["text"])
                    if sc > g_best_sc:
                        g_best_sc = sc
                        g_best_li = li
                if g_best_sc >= 52.0 and g_best_li >= 0:
                    aligned.append({
                        "start": round(seg["start"], 2),
                        "end": round(seg["end"], 2),
                        "text": lrc_entries[g_best_li]["text"],
                    })
                    last_li = g_best_li

        if aligned:
            # 清理重叠时间戳，确保严格递增
            cleaned = []
            for item in aligned:
                if cleaned and item["start"] < cleaned[-1]["end"]:
                    if item["text"] == cleaned[-1]["text"]:
                        cleaned[-1]["end"] = max(cleaned[-1]["end"], item["end"])
                        continue
                    item["start"] = cleaned[-1]["end"]
                if item["end"] - item["start"] >= 0.2:
                    cleaned.append(item)
            if cleaned:
                return "whisper_matched", cleaned, {
                    "best_offset": round(best_offset, 3) if best_offset is not None else None,
                    "whisper_segments": len(segments),
                    "matched_lines": len(cleaned),
                }

    # ---- Step 3: 兜底（防止出现空轴） ----
    if has_timestamps:
        fallback_off = best_offset if best_offset is not None else nominal_offset
        fb_lines = []
        for lrc in lrc_entries:
            st = lrc["start"] + fallback_off
            ed = lrc["end"] + fallback_off
            if ed <= 0.15 or st >= clip_duration - 0.15:
                continue
            st_c = max(0.0, round(st, 2))
            ed_c = min(clip_duration, round(ed, 2))
            if ed_c - st_c >= 0.25:
                fb_lines.append({"start": st_c, "end": ed_c, "text": lrc["text"]})
        if fb_lines:
            return "lrc_fallback", fb_lines, {"fallback_offset": round(fallback_off, 3)}

    if segments:
        return "whisper_only", [
            {"start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"]}
            for s in segments
        ], {"reason": "lrc_unmatched_fallback"}

    return "empty", [], {"reason": "no_speech_and_no_lrc"}


def main():
    global CATALOG_PATH, TMP_ROOT, WAV_DIR, LRC_DIR, OUT_DIR
    parser = argparse.ArgumentParser(description="使用 faster-whisper + rapidfuzz 进行语音级精准歌词对轴")
    parser.add_argument("--work-dir", default=".", help="工程目录（含 songs_catalog.json）")
    parser.add_argument("--tmp-dir", default="", help="中间缓存目录（默认 <work-dir>/_cache）")
    parser.add_argument("--ranks", required=True, help="逗号分隔的排名列表，例如 1,7,10,14")
    parser.add_argument("--model", default="small", help="Whisper 模型规格（推荐 base 或 small，默认 small）")
    parser.add_argument("--catalog", default="", help="可选：显式指定 songs_catalog.json 路径")
    args = parser.parse_args()

    work_dir = Path(args.work_dir).resolve()
    TMP_ROOT = Path(args.tmp_dir).resolve() if args.tmp_dir else (work_dir / "_cache")
    WAV_DIR = TMP_ROOT / "align_wav"
    LRC_DIR = TMP_ROOT / "lyrics"
    OUT_DIR = TMP_ROOT / "aligned_lyrics"
    catalog_path = Path(args.catalog).resolve() if args.catalog else (work_dir / "songs_catalog.json")

    ensure_proxy_and_cache()

    target_ranks = [int(x.strip()) for x in args.ranks.split(",") if x.strip()]
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    by_rank = {int(item["rank"]): item for item in catalog}

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WAV_DIR.mkdir(parents=True, exist_ok=True)

    print(f"[INFO] 正在加载 faster-whisper 模型: {args.model} (device=cpu, compute_type=int8)...", flush=True)
    from faster_whisper import WhisperModel

    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    print("[INFO] 模型加载完成，开始逐首对齐...", flush=True)

    summary = []
    for rank in target_ranks:
        song = by_rank.get(rank)
        if not song:
            print(f"[WARN] Rank {rank:02d} 不在 songs_catalog.json 中，跳过。", flush=True)
            continue

        title = song.get("title", "")
        artist = song.get("artist", "")
        mv_file = song.get("mv_file", "")
        clip_start = float(song.get("clip_start", 0.0))
        clip_duration = float(song.get("clip_duration", 20.0))
        lrc_file = Path(song.get("lyrics_file") or (LRC_DIR / f"rank_{rank:02d}.lrc"))
        catalog_lang = song.get("lang", "")

        print(f"\n[Rank {rank:02d}] {title} - {artist} | clip=[{clip_start:.2f}s, +{clip_duration:.2f}s]", flush=True)

        if not mv_file or not Path(mv_file).exists():
            print(f"  [ERR] 视频文件不存在: {mv_file}", flush=True)
            continue

        wav_path = WAV_DIR / f"rank_{rank:02d}.wav"
        extract_clip_wav(mv_file, clip_start, clip_duration, wav_path)

        lrc_entries, has_ts = parse_lrc(lrc_file)
        whisper_lang = detect_whisper_language(lrc_entries, catalog_lang)
        print(f"  LRC 行数={len(lrc_entries)} (带时间戳={has_ts}) | 推断语言={whisper_lang} (catalog={catalog_lang})", flush=True)

        hotwords = build_hotwords(lrc_entries, has_ts, clip_start, clip_duration)
        segments, det_lang = transcribe_clip(model, wav_path, whisper_lang, clip_duration, hotwords=hotwords)
        segments = split_long_segments_with_words(segments, lrc_entries)
        print(f"  Whisper 检出 {len(segments)} 段人声 (lang={det_lang})", flush=True)
        for s in segments[:3]:
            print(f"    ASR [{s['start']:5.2f} -> {s['end']:5.2f}] {s['text']}", flush=True)

        method, aligned_lines, debug_info = align_with_lrc(
            segments=segments,
            lrc_entries=lrc_entries,
            has_timestamps=has_ts,
            clip_start=clip_start,
            clip_duration=clip_duration,
        )

        out_obj = {
            "rank": rank,
            "method": method,
            "lines": aligned_lines,
        }
        out_path = OUT_DIR / f"aligned_{rank:02d}.json"
        out_path.write_text(json.dumps(out_obj, ensure_ascii=False, indent=2), encoding="utf-8")

        print(f"  => 输出 {out_path.name} | method={method} | lines={len(aligned_lines)} | {debug_info}", flush=True)
        for ln in aligned_lines[:2]:
            print(f"     [{ln['start']:5.2f} -> {ln['end']:5.2f}] {ln['text']}", flush=True)

        summary.append({
            "rank": rank,
            "title": title,
            "artist": artist,
            "method": method,
            "count": len(aligned_lines),
            "sample": aligned_lines[:2],
            "debug": debug_info,
        })

    print("\n================ 对齐汇总 ================", flush=True)
    for item in summary:
        print(f"Rank {item['rank']:02d} ({item['title']}): method={item['method']}, lines={item['count']}", flush=True)


if __name__ == "__main__":
    main()
