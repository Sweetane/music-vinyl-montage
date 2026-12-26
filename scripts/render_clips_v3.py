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
    make_vinyl_disc,
    make_vinyl_shadow,
    make_vinyl_shadow_and_arm,
    make_vinyl_arm_large,
    make_song_overlay,
    make_vinyl_showcase_bg,
)

CATALOG_PATH = Path(r"d:\desktop\qq音乐年度报告\MV年度混剪\songs_catalog.json")
WM_SPEC_PATH = Path(r"d:\desktop\qq音乐年度报告\MV年度混剪\watermark_crop_spec.json")
TMP_ROOT = Path(r"E:\antigravity\tmp\qq_mv_montage")
CLIPS_DIR = TMP_ROOT / "clips_v4"
UI_DIR = TMP_ROOT / "ui_cache_v4"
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
    核心防跳行算法：
    统一按放大高亮态（scale=1.0）的字号 ref_font 来计算换行点，
    并优先尊重显式 `\n` 换行！保证同一句在缩小态和放大态下行数完全一致，绝不缩放跳行！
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
        is_cjk = any("\u3040" <= ch <= "\u9fff" for ch in para)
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


def render_locked_block(orig_lines: list[str], trans_lines: list[str], scale_ratio: float, alpha: float, max_w: int = 940) -> Image.Image:
    if alpha <= 0.01:
        return Image.new("RGBA", (max_w, 10), (0, 0, 0, 0))
    # 拉大主次字号对比：当前高亮句 44px/28px，非当前句按 0.62x 显著缩小至 ~27px/17px
    orig_size = max(16, int(round(44 * scale_ratio)))
    trans_size = max(13, int(round(28 * scale_ratio)))
    f_orig = ImageFont.truetype(FONT_BOLD if scale_ratio >= 0.88 else FONT_REG, orig_size)
    f_trans = ImageFont.truetype(FONT_REG, trans_size)

    tmp = Image.new("RGBA", (max_w, 280), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    a_orig = int(round(255 * alpha))
    a_trans = int(round(215 * alpha))
    a_shadow = int(round(135 * alpha))

    y = 4
    for ln in orig_lines:
        d.text((2, y + 2), ln, font=f_orig, fill=(0, 0, 0, a_shadow))
        d.text((0, y), ln, font=f_orig, fill=(255, 255, 255, a_orig))
        y += orig_size + 8
    if trans_lines:
        y += 2
        for ln in trans_lines:
            d.text((2, y + 2), ln, font=f_trans, fill=(0, 0, 0, a_shadow))
            d.text((0, y), ln, font=f_trans, fill=(224, 232, 244, a_trans))
            y += trans_size + 6
    return tmp.crop((0, 0, max_w, max(10, y + 4)))


def render_scrolling_vinyl(song: dict, all_lines: list[dict], clip_start: float, clip_dur: float, shared_arm_lg: Path, out_mp4: Path):
    rk = song["rank"]
    bg_png = UI_DIR / f"vinyl_bg_{rk:02d}.png"
    vinyl_lg_png = UI_DIR / f"vinyl_lg_{rk:02d}.png"
    make_vinyl_showcase_bg(song, song.get("cover_file") or "", bg_png)
    make_vinyl_disc(song.get("cover_file") or "", vinyl_lg_png, size=500)

    BOX_X, BOX_Y, BOX_W, BOX_H = 840, 372, 960, 620
    FPS = 30
    total_frames = int(round(clip_dur * FPS))
    TRANS_DUR = 0.45

    # 用高亮态（scale=1.0，44px/28px）预先锁定每句换行，彻底杜绝缩放跳行！
    ref_orig_font = ImageFont.truetype(FONT_BOLD, 44)
    ref_trans_font = ImageFont.truetype(FONT_REG, 28)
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
    SLOT_Y = {-2: -22, -1: 36, 0: 148, 1: 306, 2: 406, 3: 495}
    SLOT_SCALE = {-2: 0.54, -1: 0.62, 0: 1.00, 1: 0.62, 2: 0.54, 3: 0.50}
    SLOT_ALPHA = {-2: 0.00, -1: 0.38, 0: 1.00, 1: 0.38, 2: 0.14, 3: 0.00}

    def lerp(a, b, p):
        return a + (b - a) * p

    first_in_idx = 0
    for i, it in enumerate(locked_items):
        if it["start"] >= 0:
            first_in_idx = i
            break

    if not has_lrc:
        filter_complex = (
            f"[1:v]fps=30,format=rgba[bg];"
            f"[2:v]format=rgba,rotate=2*PI*t/16:c=none:ow=500:oh=500[disc];"
            f"[bg][disc]overlay=210:290:shortest=1[v1];"
            f"[v1][3:v]overlay=0:0:shortest=1,format=yuv420p[vout];"
            f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[aout]"
        )
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{clip_start:.2f}", "-t", f"{clip_dur:.2f}", "-i", str(song["mv_file"]),
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", "30", "-i", str(bg_png),
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", "30", "-i", str(vinyl_lg_png),
            "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(shared_arm_lg),
            "-filter_complex", filter_complex,
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest", str(out_mp4),
        ]
        subprocess.run(cmd, check=True, timeout=240)
        return

    filter_complex = (
        f"[1:v]fps=30,format=rgba[bg];"
        f"[2:v]format=rgba,rotate=2*PI*t/16:c=none:ow=500:oh=500[disc];"
        f"[bg][disc]overlay=210:290:shortest=1[v1];"
        f"[v1][3:v]overlay=0:0:shortest=1[v2];"
        f"[v2][4:v]overlay={BOX_X}:{BOX_Y}:shortest=1,format=yuv420p[vout];"
        f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[aout]"
    )
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{clip_start:.2f}", "-t", f"{clip_dur:.2f}", "-i", str(song["mv_file"]),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", "30", "-i", str(bg_png),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", "30", "-i", str(vinyl_lg_png),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(shared_arm_lg),
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{BOX_W}x{BOX_H}", "-r", "30", "-i", "pipe:0",
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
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


def build_mv_right_ass(lines: list[dict], clip_dur: float, out_ass: Path, tight: bool = False):
    """MV 全屏模式右下角右对齐微软雅黑粗体大号双语字幕（常规原语62px/译文40px；歌名偏宽曲目原语56px/译文36px，右边距115px）"""
    orig_fs = 56 if tight else 62
    trans_fs = 36 if tight else 40
    margin_l = 860 if tight else 760
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: MVRightOrig,Microsoft YaHei UI,{orig_fs},&H00FFFFFF,&H00CCCCCC,&H00080A0E,&H96000000,-1,0,0,0,100,100,1.0,0,1,2.6,1.8,3,{margin_l},115,96,1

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


def render_one_song(song: dict, wm_specs: dict, trans_db: dict, shared_shadow_sm: Path, shared_arm_sm: Path, shared_arm_lg: Path, force: bool = False):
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
    if mode == "mv" and not has_video:
        mode = "vinyl"

    clip_start = float(song.get("clip_start") or 0.0)
    clip_dur = float(song.get("clip_duration") or 18.0)
    if clip_start + clip_dur > dur - 0.25:
        clip_dur = max(6.0, dur - clip_start - 0.25)

    show_lyrics = bool(song.get("show_lyrics", False))
    lines = load_song_lines(song, clip_start, clip_dur, trans_db) if show_lyrics else []

    if mode == "vinyl":
        try:
            render_scrolling_vinyl(song, lines, clip_start, clip_dur, shared_arm_lg, out_clip)
            return rk, True, f"vinyl_scroll(lrc={len(lines)},{clip_start:.1f}s+{clip_dur:.0f}s)"
        except Exception as e:
            return rk, False, str(e)[:140]

    # MV 全屏模式
    vinyl_png = UI_DIR / f"vinyl_sm_{rk:02d}.png"
    overlay_png = UI_DIR / f"overlay_{rk:02d}.png"
    make_vinyl_disc(song.get("cover_file") or "", vinyl_png, size=SMALL_DISC_SIZE)
    make_song_overlay(song, overlay_png)

    sub_filter = ""
    if show_lyrics and lines:
        ass_path = UI_DIR / f"sub_v3_{rk:02d}.ass"
        is_tight = rk in (10, 18, 38)
        cnt = build_mv_right_ass(lines, clip_dur, ass_path, tight=is_tight)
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

    aspect = (eff_w / eff_h) if (eff_w and eff_h) else 1.777
    if 1.55 <= aspect <= 2.05:
        base_chain = f"[0:v]{pre_crop}scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,format=rgba[bg]"
    else:
        base_chain = (
            f"[0:v]{pre_crop}fps=30,split=2[vbg][vfg];"
            f"[vbg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=26:5,eq=brightness=-0.16:saturation=0.85[bgblur];"
            f"[vfg]scale=1920:1080:force_original_aspect_ratio=decrease[fgfit];"
            f"[bgblur][fgfit]overlay=(W-w)/2:(H-h)/2,format=rgba[bg]"
        )

    filter_complex = (
        f"{base_chain};"
        f"[bg][1:v]overlay=0:0[v1];"
        f"[v1][2:v]overlay=0:0[v2];"
        f"[3:v]format=rgba,rotate=2*PI*t/14:c=none:ow={SMALL_DISC_SIZE}:oh={SMALL_DISC_SIZE}[disc];"
        f"[v2][disc]overlay={SMALL_DISC_X}:{SMALL_DISC_Y}:shortest=1[v3];"
        f"[v3][4:v]overlay=0:0:shortest=1,format=yuv420p{sub_filter}[vout];"
        f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,aformat=channel_layouts=stereo[aout]"
    )
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{clip_start:.2f}", "-t", f"{clip_dur:.2f}", "-i", str(media),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(overlay_png),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(shared_shadow_sm),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-r", "30", "-i", str(vinyl_png),
        "-loop", "1", "-t", f"{clip_dur:.2f}", "-i", str(shared_arm_sm),
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_clip),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600, encoding="utf-8", errors="replace")
    if res.returncode == 0 and out_clip.exists() and out_clip.stat().st_size > 100_000:
        return rk, True, f"mv_v3(lrc={'ON' if sub_filter else 'OFF'},{clip_start:.1f}s+{clip_dur:.0f}s)"
    err = (res.stderr or "").strip().splitlines()
    return rk, False, (err[-1] if err else f"rc={res.returncode}")[:140]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ranks", type=str, default="")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()

    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    UI_DIR.mkdir(parents=True, exist_ok=True)

    shared_shadow_sm = UI_DIR / "shared_shadow_sm.png"
    shared_arm_sm = UI_DIR / "shared_arm_sm.png"
    shared_arm_lg = UI_DIR / "shared_arm_lg.png"
    make_vinyl_shadow(shared_shadow_sm)
    make_vinyl_shadow_and_arm(shared_arm_sm)
    make_vinyl_arm_large(shared_arm_lg)

    wm_specs = json.loads(WM_SPEC_PATH.read_text(encoding="utf-8")) if WM_SPEC_PATH.exists() else {}
    trans_db = json.loads(TRANS_PATH.read_text(encoding="utf-8")) if TRANS_PATH.exists() else {}
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if args.ranks:
        want = {int(x.strip()) for x in args.ranks.split(",") if x.strip()}
        targets = [s for s in catalog if s["rank"] in want]
    else:
        targets = catalog

    print(f"Rendering V3 clips ({len(targets)} songs, workers={args.workers})...", flush=True)
    ok_cnt = 0
    fails = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(render_one_song, s, wm_specs, trans_db, shared_shadow_sm, shared_arm_sm, shared_arm_lg, args.force): s for s in targets}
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
