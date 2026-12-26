import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
from ui_renderer import (
    SMALL_DISC_SIZE,
    SMALL_DISC_X,
    SMALL_DISC_Y,
    LARGE_DISC_CX,
    LARGE_DISC_CY,
    LARGE_DISC_SIZE,
    PORTRAIT_W,
    PORTRAIT_H,
    PORTRAIT_LARGE_DISC_SIZE,
    PORTRAIT_LARGE_DISC_CX,
    PORTRAIT_LARGE_DISC_CY,
    PORTRAIT_LARGE_DISC_X,
    PORTRAIT_LARGE_DISC_Y,
    PORTRAIT_SMALL_DISC_SIZE,
    PORTRAIT_SMALL_DISC_X,
    PORTRAIT_SMALL_DISC_Y,
    calc_tracking_angles_deg,
    make_tonearm_tracking_parts,
    make_vinyl_disc,
    make_vinyl_shadow,
    make_vinyl_shadow_and_arm,
    make_vinyl_arm_large,
    make_vinyl_arm_large_portrait,
    make_vinyl_arm_small_portrait,
    make_song_overlay,
    make_song_overlay_portrait,
    make_vinyl_showcase_bg,
    make_vinyl_showcase_bg_portrait,
)

# 运行时由 --work-dir / --tmp-dir 动态绑定，无硬编码个人目录
CATALOG_PATH = Path("songs_catalog.json")
WM_SPEC_PATH = Path("watermark_crop_spec.json")
TMP_ROOT = Path("E:/antigravity/tmp/music_vinyl_montage")
CLIPS_DIR = TMP_ROOT / "clips"
UI_DIR = TMP_ROOT / "ui_cache"
ALIGNED_DIR = TMP_ROOT / "aligned_lyrics"
TRANS_PATH = TMP_ROOT / "bilingual_translations.json"

FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def probe_media(path: str):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height",
        "-of", "json", str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
    data = json.loads(res.stdout or "{}")
    dur = float((data.get("format") or {}).get("duration") or 0)
    w = h = 0
    has_video = False
    for st in data.get("streams") or []:
        if st.get("codec_type") == "video":
            has_video = True
            w = int(st.get("width") or 0)
            h = int(st.get("height") or 0)
            break
    return dur, has_video, w, h


def norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\\N", " ").replace("\n", " ").strip()).lower()


def lookup_translation(rank: int, text: str, trans_db: dict) -> str:
    mp = trans_db.get(str(rank)) or {}
    if not mp:
        return ""
    if text in mp:
        return mp[text]
    clean = text.replace("\n", "").replace("\\N", "").strip()
    if clean in mp:
        return mp[clean]
    nk = norm_key(text)
    for k, v in mp.items():
        if norm_key(k) == nk:
            return v
    # 宽松包含匹配（应对标点细微差异）
    nk2 = re.sub(r"[^\w\u3040-\u9fff]+", "", nk)
    if len(nk2) >= 4:
        for k, v in mp.items():
            kk2 = re.sub(r"[^\w\u3040-\u9fff]+", "", norm_key(k))
            if kk2 == nk2:
                return v
    return ""


def parse_lrc(lrc_path: str):
    if not lrc_path or not Path(lrc_path).exists():
        return []
    raw = Path(lrc_path).read_text(encoding="utf-8", errors="ignore")
    lines = []
    ts_re = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
    for row in raw.splitlines():
        matches = ts_re.findall(row)
        text = ts_re.sub("", row).strip()
        if not text or any(k in text for k in ["作词", "作曲", "编曲", "制作人", "混音", "母带", "词：", "曲：", "Lyricist", "Composer"]):
            continue
        for m, s in matches:
            t = int(m) * 60 + float(s)
            lines.append((t, text))
    lines.sort(key=lambda x: x[0])
    return lines


def load_song_lines(song: dict, clip_start: float, clip_dur: float, trans_db: dict) -> list[dict]:
    """返回该首歌曲的完整歌词列表（纯黑胶含前后上下文，外语自动挂载中文翻译）"""
    rk = song["rank"]
    aligned_json = ALIGNED_DIR / f"aligned_{rk:02d}.json"
    out = []
    if aligned_json.exists():
        try:
            data = json.loads(aligned_json.read_text(encoding="utf-8"))
            for item in data.get("lines") or []:
                txt = (item.get("text") or "").strip()
                if not txt:
                    continue
                st = float(item.get("start", 0))
                ed = float(item.get("end", st + 3.0))
                tr = (item.get("trans") or "").strip() or lookup_translation(rk, txt, trans_db)
                out.append({"start": st, "end": ed, "text": txt, "trans": tr})
        except Exception:
            pass

    if not out:
        lrc_lines = parse_lrc(song.get("lyrics_file") or "")
        for i, (t0, txt) in enumerate(lrc_lines):
            t1 = lrc_lines[i + 1][0] if i + 1 < len(lrc_lines) else t0 + 4.2
            s_rel = t0 - clip_start
            e_rel = t1 - clip_start
            if s_rel >= -20.0 and s_rel <= clip_dur + 20.0:
                tr = lookup_translation(rk, txt, trans_db)
                out.append({"start": s_rel, "end": e_rel, "text": txt, "trans": tr})
    return out


def split_lines_locked(text: str, max_w: int, ref_font: ImageFont.FreeTypeFont) -> list[str]:
    """
    核心防跳行 + 智能均衡断行算法：
    1. 统一按放大高亮态（scale=1.0）的字号 ref_font 计算换行，保证缩放过程行数 100% 恒定；
    2. 优先尊重显式 `\n` 主动换行；
    3. 当单行超过 max_w 时，优先在中/日/英标点或中点附近均衡折行，避免第二行孤零零只剩 1~2 个字！
    """
    if not text:
        return []
    tmp = Image.new("RGBA", (10, 10))
    d = ImageDraw.Draw(tmp)
    result = []
    for para in text.replace("\\N", "\n").split("\n"):
        para = para.strip()
        if not para:
            continue
        bb_full = d.textbbox((0, 0), para, font=ref_font)
        if bb_full[2] - bb_full[0] <= max_w:
            result.append(para)
            continue

        # 超长时优先在靠近中段的标点（，。、！？,!?）处优雅断行，实现视觉均衡
        is_cjk = any("\u3040" <= ch <= "\u9fff" for ch in para)
        puncts = "，。、！？；,!?;"
        best_split = None
        mid = len(para) / 2.0
        for idx, ch in enumerate(para):
            if ch in puncts and 2 <= idx <= len(para) - 3:
                left = para[: idx + 1].strip()
                right = para[idx + 1 :].strip()
                lw = d.textbbox((0, 0), left, font=ref_font)[2]
                rw = d.textbbox((0, 0), right, font=ref_font)[2]
                if lw <= max_w and rw <= max_w:
                    if best_split is None or abs(idx - mid) < abs(best_split[0] - mid):
                        best_split = (idx, left, right)
        if best_split is not None:
            result.extend([best_split[1], best_split[2]])
            continue

        tokens = list(para) if is_cjk else para.split(" ")
        sep = "" if is_cjk else " "
        cur = ""
        for tok in tokens:
            cand = (cur + sep + tok).strip() if cur else tok
            bb = d.textbbox((0, 0), cand, font=ref_font)
            if bb[2] - bb[0] <= max_w or not cur:
                cur = cand
            else:
                result.append(cur)
                cur = tok
        if cur:
            result.append(cur)
    return result[:2]


def render_locked_block(
    orig_lines: list[str],
    trans_lines: list[str],
    scale_ratio: float,
    alpha: float,
    max_w: int = 940,
    center: bool = False,
    base_orig_fs: int = 44,
    base_trans_fs: int = 28,
) -> Image.Image:
    if alpha <= 0.01:
        return Image.new("RGBA", (max_w, 10), (0, 0, 0, 0))
    # 拉大主次字号对比：横屏 44px/28px，竖屏放大至 58px/36px，非当前句按 0.62x 显著缩小
    orig_size = max(16, int(round(base_orig_fs * scale_ratio)))
    trans_size = max(13, int(round(base_trans_fs * scale_ratio)))
    f_orig = ImageFont.truetype(FONT_BOLD if scale_ratio >= 0.88 else FONT_REG, orig_size)
    f_trans = ImageFont.truetype(FONT_REG, trans_size)

    tmp = Image.new("RGBA", (max_w, 380), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    a_orig = int(round(255 * alpha))
    a_trans = int(round(215 * alpha))
    a_shadow = int(round(135 * alpha))

    y = 4
    for ln in orig_lines:
        tw = d.textbbox((0, 0), ln, font=f_orig)[2]
        x = max(0, (max_w - tw) // 2) if center else 0
        d.text((x + 2, y + 2), ln, font=f_orig, fill=(0, 0, 0, a_shadow))
        d.text((x, y), ln, font=f_orig, fill=(255, 255, 255, a_orig))
        y += orig_size + 10
    if trans_lines:
        y += 3
        for ln in trans_lines:
            tw = d.textbbox((0, 0), ln, font=f_trans)[2]
            x = max(0, (max_w - tw) // 2) if center else 0
            d.text((x + 2, y + 2), ln, font=f_trans, fill=(0, 0, 0, a_shadow))
            d.text((x, y), ln, font=f_trans, fill=(224, 232, 244, a_trans))
            y += trans_size + 7
    return tmp.crop((0, 0, max_w, max(10, y + 6)))


def render_scrolling_vinyl(
    song: dict,
    all_lines: list[dict],
    clip_start: float,
    clip_dur: float,
    shared_arm_lg: Path,
    out_mp4: Path,
    aspect: str = "16:9",
    total_songs: int = 1,
    show_rank: bool | None = None,
    watermark_text: str = "",
    fps: int = 30,
    crf: int = 19,
    hybrid_mv: bool = False,
    song_dur: float = 210.0,
):
    rk = song["rank"]
    is_portrait = (aspect == "9:16")
    bg_png = UI_DIR / f"vinyl_bg_{'p' if is_portrait else 'l'}_{rk:02d}.png"
    disc_sz = PORTRAIT_LARGE_DISC_SIZE if is_portrait else 500
    disc_x = PORTRAIT_LARGE_DISC_X if is_portrait else 210
    disc_y = PORTRAIT_LARGE_DISC_Y if is_portrait else 290
    vinyl_lg_png = UI_DIR / f"vinyl_lg_{'p' if is_portrait else 'l'}_{rk:02d}.png"

    if is_portrait:
        make_vinyl_showcase_bg_portrait(song, song.get("cover_file") or "", bg_png, total_songs=total_songs, show_rank=show_rank, watermark_text=watermark_text)
    else:
        make_vinyl_showcase_bg(song, song.get("cover_file") or "", bg_png, total_songs=total_songs, show_rank=show_rank, watermark_text=watermark_text)
    make_vinyl_disc(song.get("cover_file") or "", vinyl_lg_png, size=disc_sz)

    if is_portrait:
        # 9:16 竖屏：大幅放大字号（58px/36px）、严格水平居中、舒展铺满下半屏不空荡
        BOX_X, BOX_Y, BOX_W, BOX_H = 60, 900, 960, 930
        SLOT_Y = {-2: -24, -1: 68, 0: 255, 1: 505, 2: 675, 3: 830}
        BASE_ORIG_FS, BASE_TRANS_FS = 58, 36
    else:
        BOX_X, BOX_Y, BOX_W, BOX_H = 840, 372, 960, 620
        SLOT_Y = {-2: -22, -1: 36, 0: 148, 1: 306, 2: 406, 3: 495}
        BASE_ORIG_FS, BASE_TRANS_FS = 44, 28
    FPS = fps
    total_frames = int(round(clip_dur * FPS))
    TRANS_DUR = 0.45

    # 用高亮态（scale=1.0）预先锁定每句换行，彻底杜绝缩放跳行！
    ref_orig_font = ImageFont.truetype(FONT_BOLD, BASE_ORIG_FS)
    ref_trans_font = ImageFont.truetype(FONT_REG, BASE_TRANS_FS)
    locked_items = []
    for item in all_lines:
        o_lns = split_lines_locked(item["text"], BOX_W - 24, ref_orig_font)
        t_lns = split_lines_locked(item.get("trans", ""), BOX_W - 24, ref_trans_font) if item.get("trans") else []
        locked_items.append({
            "start": item["start"],
            "end": item["end"],
            "orig_lines": o_lns,
            "trans_lines": t_lns,
        })

    # 仅保留片段内 + 前后上下文，若整首无歌词则只出大黑胶
    has_lrc = bool(locked_items)

    # 整体上移 + 拉大主次字号与透明度对比（聚焦句 1.0x/1.0a，上下句 0.62x/0.38a）
    SLOT_SCALE = {-2: 0.54, -1: 0.62, 0: 1.00, 1: 0.62, 2: 0.54, 3: 0.50}
    SLOT_ALPHA = {-2: 0.00, -1: 0.38, 0: 1.00, 1: 0.38, 2: 0.14, 3: 0.00}

    def lerp(a, b, p):
        return a + (b - a) * p

    first_in_idx = 0
    for i, it in enumerate(locked_items):
        if it["start"] >= 0:
            first_in_idx = i
            break

    W_OUT = PORTRAIT_W if is_portrait else 1920
    H_OUT = PORTRAIT_H if is_portrait else 1080
    if hybrid_mv:
        # 模式 C（动态 MV 氛围黑胶）：底层用强高斯模糊+暗化的原 MV/Live 流动光影，叠加半透明纯黑胶排版层
        bg_chain = (
            f"[0:v]scale={W_OUT}:{H_OUT}:force_original_aspect_ratio=increase,crop={W_OUT}:{H_OUT},"
            f"fps={fps},boxblur=36:6,eq=brightness=-0.26:saturation=0.78,format=rgba[mvbg];"
            f"[1:v]fps={fps},format=rgba,colorchannelmixer=aa=0.45[uibg];"
            f"[mvbg][uibg]overlay=0:0[bg]"
        )
    else:
        bg_chain = f"[1:v]fps={fps},format=rgba[bg]"

    # 真实物理音轨进度追踪：若存在 Nano Banana 可拆分写实唱机部件，用 FFmpeg 原生 rotate 表达式让唱臂随歌曲进度缓慢向内扫盘（零 Token 消耗！）
    arm_piv_png = UI_DIR / f"arm_piv_{'p' if is_portrait else 'l'}.png"
    base_lyr_png = UI_DIR / f"base_lyr_{'p' if is_portrait else 'l'}.png"
    disc_cx = PORTRAIT_LARGE_DISC_CX if is_portrait else LARGE_DISC_CX
    disc_cy = PORTRAIT_LARGE_DISC_CY if is_portrait else LARGE_DISC_CY
    track_info = make_tonearm_tracking_parts(W_OUT, H_OUT, disc_cx, disc_cy, disc_sz, arm_piv_png, base_lyr_png)
    if track_info is not None:
        arm_ox, arm_oy, arm_box = track_info
        a0_deg, a1_deg = calc_tracking_angles_deg(clip_start, clip_dur, song_dur)
        a0_rad = a0_deg * 3.1415926535 / 180.0
        rate_rad = ((a1_deg - a0_deg) * 3.1415926535 / 180.0) / max(0.1, clip_dur)
        # 顺时针向内扫入（FFmpeg rotate 正值为顺时针）
        arm_chain = (
            f"[3:v]format=rgba,rotate={a0_rad:.6f}+{rate_rad:.6f}*t:c=none:ow={arm_box}:oh={arm_box}[armrot];"
            f"[v1][armrot]overlay={arm_ox}:{arm_oy}:shortest=1[v1a];"
            f"[v1a][4:v]overlay=0:0:shortest=1"
        )
        arm_inputs = [
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", str(fps), "-i", str(arm_piv_png),
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(base_lyr_png),
        ]
        pipe_idx = 5
    else:
        arm_chain = "[v1][3:v]overlay=0:0:shortest=1"
        arm_inputs = ["-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(shared_arm_lg)]
        pipe_idx = 4

    if not has_lrc:
        filter_complex = (
            f"{bg_chain};"
            f"[2:v]format=rgba,rotate=2*PI*t/16:c=none:ow={disc_sz}:oh={disc_sz}[disc];"
            f"[bg][disc]overlay={disc_x}:{disc_y}:shortest=1[v1];"
            f"{arm_chain},format=yuv420p[vout];"
            f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[aout]"
        )
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{clip_start:.2f}", "-t", f"{clip_dur:.2f}", "-i", str(song["mv_file"]),
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", str(fps), "-i", str(bg_png),
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", str(fps), "-i", str(vinyl_lg_png),
            *arm_inputs,
            "-filter_complex", filter_complex,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest", str(out_mp4),
        ]
        subprocess.run(cmd, check=True, timeout=240)
        return

    filter_complex = (
        f"{bg_chain};"
        f"[2:v]format=rgba,rotate=2*PI*t/16:c=none:ow={disc_sz}:oh={disc_sz}[disc];"
        f"[bg][disc]overlay={disc_x}:{disc_y}:shortest=1[v1];"
        f"{arm_chain}[v2];"
        f"[v2][{pipe_idx}:v]overlay={BOX_X}:{BOX_Y}:shortest=1,format=yuv420p[vout];"
        f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[aout]"
    )
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{clip_start:.2f}", "-t", f"{clip_dur:.2f}", "-i", str(song["mv_file"]),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", str(fps), "-i", str(bg_png),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", str(fps), "-i", str(vinyl_lg_png),
        *arm_inputs,
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{BOX_W}x{BOX_H}", "-r", str(fps), "-i", "pipe:0",
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    static_cache = {}

    for fidx in range(total_frames):
        t = fidx / FPS
        cur_idx = max(0, first_in_idx - 1)
        for i, it in enumerate(locked_items):
            if t >= it["start"]:
                cur_idx = i

        t_since = t - locked_items[cur_idx]["start"]
        if t_since < TRANS_DUR and cur_idx > 0 and locked_items[cur_idx]["start"] >= 0:
            p = ease_out_cubic(t_since / TRANS_DUR)
            cache_key = None
        else:
            p = 1.0
            cache_key = cur_idx

        if cache_key is not None and cache_key in static_cache:
            proc.stdin.write(static_cache[cache_key])
            continue

        canvas = Image.new("RGBA", (BOX_W, BOX_H), (0, 0, 0, 0))
        for rel in [-2, -1, 0, 1, 2]:
            idx = cur_idx + rel
            if idx < 0 or idx >= len(locked_items):
                continue
            prev_rel = min(3, rel + 1)
            y_pos = int(round(lerp(SLOT_Y[prev_rel], SLOT_Y[rel], p)))
            sc = lerp(SLOT_SCALE[prev_rel], SLOT_SCALE[rel], p)
            al = lerp(SLOT_ALPHA[prev_rel], SLOT_ALPHA[rel], p)
            if al <= 0.01:
                continue
            blk = render_locked_block(
                locked_items[idx]["orig_lines"],
                locked_items[idx]["trans_lines"],
                scale_ratio=sc,
                alpha=al,
                max_w=BOX_W,
                center=is_portrait,
                base_orig_fs=BASE_ORIG_FS,
                base_trans_fs=BASE_TRANS_FS,
            )
            canvas.alpha_composite(blk, dest=(0, max(-blk.height + 1, y_pos)))

        raw = canvas.tobytes()
        if cache_key is not None:
            static_cache[cache_key] = raw
        proc.stdin.write(raw)

    proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", errors="ignore")
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(err[-200:])


def fmt_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def build_mv_right_ass(lines: list[dict], clip_dur: float, out_ass: Path, tight: bool = False, aspect: str = "16:9"):
    """MV 模式双语字幕：16:9 横屏右下角右对齐；9:16 竖屏底部居中大号双语"""
    if aspect == "9:16":
        play_x, play_y = PORTRAIT_W, PORTRAIT_H
        orig_fs, trans_fs = 64, 40
        align, ml, mr, mv = 2, 60, 60, 180
    else:
        play_x, play_y = 1920, 1080
        orig_fs = 56 if tight else 62
        trans_fs = 36 if tight else 40
        align, ml, mr, mv = 3, (860 if tight else 760), 115, 96
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_x}
PlayResY: {play_y}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: MVRightOrig,Microsoft YaHei UI,{orig_fs},&H00FFFFFF,&H00CCCCCC,&H00080A0E,&H96000000,-1,0,0,0,100,100,1.0,0,1,2.6,1.8,{align},{ml},{mr},{mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows = []
    for item in lines:
        if item["end"] <= 0.05 or item["start"] >= clip_dur - 0.1:
            continue
        st = max(0.05, item["start"])
        ed = min(clip_dur - 0.1, item["end"])
        if ed - st < 0.25:
            continue
        orig = item["text"].replace("\n", "\\N").replace("{", "(").replace("}", ")")
        trans = (item.get("trans") or "").replace("\n", "\\N").replace("{", "(").replace("}", ")")
        if trans:
            txt = f"{orig}\\N{{\\fs{trans_fs}\\b0\\c&H00E4EAF4&}}{trans}"
        else:
            txt = orig
        rows.append(f"Dialogue: 0,{fmt_ass_time(st)},{fmt_ass_time(ed)},MVRightOrig,,0,0,0,,{{\\fad(150,150)}}{txt}")
    out_ass.write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
    return len(rows)


def escape_ffmpeg_path(p: Path) -> str:
    return str(p).replace("\\", "/").replace(":", "\\:")


def render_one_song(
    song: dict,
    wm_specs: dict,
    trans_db: dict,
    shared_shadow_sm: Path,
    shared_arm_sm: Path,
    shared_arm_lg: Path,
    force: bool = False,
    aspect: str = "16:9",
    total_songs: int = 1,
    show_rank: bool | None = None,
    watermark_text: str = "",
    fps: int = 30,
    crf: int = 19,
):
    rk = song["rank"]
    out_clip = CLIPS_DIR / f"clip_{rk:02d}.mp4"
    if out_clip.exists() and out_clip.stat().st_size > 200_000 and not force:
        return rk, True, "cached"

    media = song.get("mv_file")
    if not media or not Path(media).exists():
        return rk, False, "missing_media"

    dur, has_video, w, h = probe_media(media)
    if dur <= 2.0:
        return rk, False, f"bad_duration:{dur}"

    mode = song.get("render_mode") or ("mv" if has_video else "vinyl")
    if mode in ("mv", "hybrid_vinyl") and not has_video:
        mode = "vinyl"

    clip_start = float(song.get("clip_start") or 0.0)
    clip_dur = float(song.get("clip_duration") or 18.0)
    if clip_start + clip_dur > dur - 0.25:
        clip_dur = max(6.0, dur - clip_start - 0.25)

    show_lyrics = bool(song.get("show_lyrics", False))
    lines = load_song_lines(song, clip_start, clip_dur, trans_db) if show_lyrics else []

    if mode in ("vinyl", "hybrid_vinyl"):
        try:
            render_scrolling_vinyl(
                song, lines, clip_start, clip_dur, shared_arm_lg, out_clip,
                aspect=aspect, total_songs=total_songs, show_rank=show_rank, watermark_text=watermark_text,
                fps=fps, crf=crf, hybrid_mv=(mode == "hybrid_vinyl"), song_dur=dur,
            )
            return rk, True, f"{mode}({aspect},lrc={len(lines)},{clip_start:.1f}s+{clip_dur:.0f}s)"
        except Exception as e:
            return rk, False, str(e)[:140]

    # MV 模式（支持 16:9 横屏与 9:16 竖屏）
    is_portrait = (aspect == "9:16")
    disc_sz = PORTRAIT_SMALL_DISC_SIZE if is_portrait else SMALL_DISC_SIZE
    disc_x = PORTRAIT_SMALL_DISC_X if is_portrait else SMALL_DISC_X
    disc_y = PORTRAIT_SMALL_DISC_Y if is_portrait else SMALL_DISC_Y
    vinyl_png = UI_DIR / f"vinyl_sm_{'p' if is_portrait else 'l'}_{rk:02d}.png"
    overlay_png = UI_DIR / f"overlay_{'p' if is_portrait else 'l'}_{rk:02d}.png"
    make_vinyl_disc(song.get("cover_file") or "", vinyl_png, size=disc_sz)
    if is_portrait:
        make_song_overlay_portrait(song, overlay_png, total_songs=total_songs, show_rank=show_rank, watermark_text=watermark_text)
    else:
        make_song_overlay(song, overlay_png, total_songs=total_songs, show_rank=show_rank, watermark_text=watermark_text)

    sub_filter = ""
    if show_lyrics and lines:
        ass_path = UI_DIR / f"sub_v3_{rk:02d}.ass"
        title_str = str(song.get("title") or "")
        is_tight = len(title_str) >= 22 or "(feat." in title_str.lower()
        cnt = build_mv_right_ass(lines, clip_dur, ass_path, tight=is_tight, aspect=aspect)
        if cnt > 0:
            sub_filter = f",subtitles='{escape_ffmpeg_path(ass_path)}'"

    wm = wm_specs.get(str(rk))
    pre_crop = (wm.get("filter") + ",") if (wm and wm.get("filter")) else ""
    eff_w, eff_h = w, h
    if wm and wm.get("filter") and wm["filter"].startswith("crop="):
        parts = wm["filter"].replace("crop=", "").split(":")
        if len(parts) >= 2:
            try:
                eff_w, eff_h = int(parts[0]), int(parts[1])
            except Exception:
                pass

    if is_portrait:
        # 9:16 竖屏：同源模糊暗背景铺满 1080x1920 + 上中段居中叠放原比例 MV
        base_chain = (
            f"[0:v]{pre_crop}fps={fps},split=2[vbg][vfg];"
            f"[vbg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:6,eq=brightness=-0.22:saturation=0.82[bgblur];"
            f"[vfg]scale=1080:900:force_original_aspect_ratio=decrease[fgfit];"
            f"[bgblur][fgfit]overlay=(W-w)/2:260,format=rgba[bg]"
        )
    else:
        aspect_ratio = (eff_w / eff_h) if (eff_w and eff_h) else 1.777
        if 1.55 <= aspect_ratio <= 2.05:
            base_chain = f"[0:v]{pre_crop}scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps={fps},format=rgba[bg]"
        else:
            base_chain = (
                f"[0:v]{pre_crop}fps={fps},split=2[vbg][vfg];"
                f"[vbg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=26:5,eq=brightness=-0.16:saturation=0.85[bgblur];"
                f"[vfg]scale=1920:1080:force_original_aspect_ratio=decrease[fgfit];"
                f"[bgblur][fgfit]overlay=(W-w)/2:(H-h)/2,format=rgba[bg]"
            )

    # MV 模式左下角小黑胶同样接入真实物理音轨进度追踪旋转（横屏/竖屏通吃，零额外 Token！）
    w_mv = PORTRAIT_W if is_portrait else 1920
    h_mv = PORTRAIT_H if is_portrait else 1080
    disc_cx_sm = disc_x + disc_sz // 2
    disc_cy_sm = disc_y + disc_sz // 2
    arm_piv_sm = UI_DIR / f"arm_piv_sm_{'p' if is_portrait else 'l'}.png"
    base_lyr_sm = UI_DIR / f"base_lyr_sm_{'p' if is_portrait else 'l'}.png"
    track_sm = make_tonearm_tracking_parts(w_mv, h_mv, disc_cx_sm, disc_cy_sm, disc_sz, arm_piv_sm, base_lyr_sm)

    if track_sm is not None:
        sm_ox, sm_oy, sm_box = track_sm
        a0_deg, a1_deg = calc_tracking_angles_deg(clip_start, clip_dur, dur)
        a0_rad = a0_deg * 3.1415926535 / 180.0
        rate_rad = ((a1_deg - a0_deg) * 3.1415926535 / 180.0) / max(0.1, clip_dur)
        filter_complex = (
            f"{base_chain};"
            f"[bg][1:v]overlay=0:0[v1];"
            f"[v1][2:v]overlay=0:0[v2];"
            f"[3:v]format=rgba,rotate=2*PI*t/14:c=none:ow={disc_sz}:oh={disc_sz}[disc];"
            f"[v2][disc]overlay={disc_x}:{disc_y}:shortest=1[v3];"
            f"[4:v]format=rgba,rotate={a0_rad:.6f}+{rate_rad:.6f}*t:c=none:ow={sm_box}:oh={sm_box}[armrot];"
            f"[v3][armrot]overlay={sm_ox}:{sm_oy}:shortest=1[v4];"
            f"[v4][5:v]overlay=0:0:shortest=1,format=yuv420p{sub_filter}[vout];"
            f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[aout]"
        )
        arm_sm_inputs = [
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", str(fps), "-i", str(arm_piv_sm),
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(base_lyr_sm),
        ]
    else:
        filter_complex = (
            f"{base_chain};"
            f"[bg][1:v]overlay=0:0[v1];"
            f"[v1][2:v]overlay=0:0[v2];"
            f"[3:v]format=rgba,rotate=2*PI*t/14:c=none:ow={disc_sz}:oh={disc_sz}[disc];"
            f"[v2][disc]overlay={disc_x}:{disc_y}:shortest=1[v3];"
            f"[v3][4:v]overlay=0:0:shortest=1,format=yuv420p{sub_filter}[vout];"
            f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[aout]"
        )
        arm_sm_inputs = ["-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(shared_arm_sm)]

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{clip_start:.2f}", "-t", f"{clip_dur:.2f}", "-i", str(media),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(overlay_png),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(shared_shadow_sm),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", str(fps), "-i", str(vinyl_png),
        *arm_sm_inputs,
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_clip),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600, encoding="utf-8", errors="replace")
    if res.returncode == 0 and out_clip.exists() and out_clip.stat().st_size > 100_000:
        return rk, True, f"mv_v3(lrc={'ON' if sub_filter else 'OFF'},{clip_start:.1f}s+{clip_dur:.0f}s)"
    err = (res.stderr or "").strip().splitlines()
    return rk, False, (err[-1] if err else f"rc={res.returncode}")[:140]


def main():
    global CATALOG_PATH, WM_SPEC_PATH, TMP_ROOT, CLIPS_DIR, UI_DIR, ALIGNED_DIR, TRANS_PATH
    parser = argparse.ArgumentParser(description="通用音乐推歌与 MV/黑胶双模式单曲渲染器")
    parser.add_argument("--work-dir", type=str, default=".", help="工程目录（含 songs_catalog.json）")
    parser.add_argument("--tmp-dir", type=str, default="", help="大体积缓存目录（默认优先 E:/antigravity/tmp/<project> 或 <work-dir>/_cache）")
    parser.add_argument("--ranks", type=str, default="", help="指定渲染排名，如 1,3,5；留空渲染全部")
    parser.add_argument("--aspect", type=str, choices=["16:9", "9:16"], default="16:9", help="画幅比例：16:9 横屏 / 9:16 竖屏手机版")
    parser.add_argument("--fps", type=int, default=30, help="目标帧率（默认 30；高帧素材可设 60，电影感可设 24）")
    parser.add_argument("--crf", type=int, default=19, help="H.264 画质系数（默认 19；发烧高画质可设 16~17，体积略大）")
    parser.add_argument("--watermark", type=str, default="", help="右上角自定义水印文案（默认空 = 纯净无水印）")
    parser.add_argument("--hide-rank", action="store_true", help="强制隐藏左上角排名角标（单曲时默认自动隐藏）")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    work_dir = Path(args.work_dir).resolve()
    CATALOG_PATH = work_dir / "songs_catalog.json"
    WM_SPEC_PATH = work_dir / "watermark_crop_spec.json"
    if args.tmp_dir:
        TMP_ROOT = Path(args.tmp_dir).resolve()
    else:
        TMP_ROOT = work_dir / "_cache"
    CLIPS_DIR = TMP_ROOT / "clips"
    UI_DIR = TMP_ROOT / "ui_cache"
    ALIGNED_DIR = TMP_ROOT / "aligned_lyrics"
    TRANS_PATH = TMP_ROOT / "bilingual_translations.json"

    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    UI_DIR.mkdir(parents=True, exist_ok=True)

    is_portrait = (args.aspect == "9:16")
    if is_portrait:
        shared_shadow_sm = UI_DIR / "shared_shadow_sm_p.png"
        shared_arm_sm = UI_DIR / "shared_arm_sm_p.png"
        shared_arm_lg = UI_DIR / "shared_arm_lg_p.png"
        make_vinyl_shadow(shared_shadow_sm, width=PORTRAIT_W, height=PORTRAIT_H, disc_size=PORTRAIT_SMALL_DISC_SIZE, disc_x=PORTRAIT_SMALL_DISC_X, disc_y=PORTRAIT_SMALL_DISC_Y)
        make_vinyl_arm_small_portrait(shared_arm_sm)
        make_vinyl_arm_large_portrait(shared_arm_lg)
    else:
        shared_shadow_sm = UI_DIR / "shared_shadow_sm.png"
        shared_arm_sm = UI_DIR / "shared_arm_sm.png"
        shared_arm_lg = UI_DIR / "shared_arm_lg.png"
        make_vinyl_shadow(shared_shadow_sm)
        make_vinyl_shadow_and_arm(shared_arm_sm)
        make_vinyl_arm_large(shared_arm_lg)

    wm_specs = json.loads(WM_SPEC_PATH.read_text(encoding="utf-8")) if WM_SPEC_PATH.exists() else {}
    trans_db = json.loads(TRANS_PATH.read_text(encoding="utf-8")) if TRANS_PATH.exists() else {}
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    total_songs = len(catalog)
    show_rank = False if args.hide_rank else (total_songs > 1)

    if args.ranks:
        want = {int(x.strip()) for x in args.ranks.split(",") if x.strip()}
        targets = [s for s in catalog if s["rank"] in want]
    else:
        targets = catalog

    print(f"Rendering clips ({len(targets)} songs, aspect={args.aspect}, workers={args.workers})...", flush=True)
    ok_cnt = 0
    fails = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {
            ex.submit(
                render_one_song, s, wm_specs, trans_db, shared_shadow_sm, shared_arm_sm, shared_arm_lg,
                args.force, args.aspect, total_songs, show_rank, args.watermark, args.fps, args.crf,
            ): s
            for s in targets
        }
        for fut in as_completed(futs):
            s = futs[fut]
            rk, ok, msg = fut.result()
            if ok:
                ok_cnt += 1
                print(f"[OK {ok_cnt:02d}/{len(targets)}] #{rk:02d} {s['title']} => {msg}", flush=True)
            else:
                fails.append((rk, s["title"], msg))
                print(f"[FAIL] #{rk:02d} {s['title']} => {msg}", flush=True)

    print(f"\nV3 Render summary: {ok_cnt}/{len(targets)} OK, {len(fails)} failed.", flush=True)


if __name__ == "__main__":
    main()
