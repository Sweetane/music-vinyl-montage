import math
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from ui_renderer import load_font, _draw_text_soft_shadow, _measure_spaced_text

COVERS_DIR = Path(r"E:\antigravity\tmp\qq_mv_montage\covers")
CARDS_DIR = Path(r"E:\antigravity\tmp\qq_mv_montage\cards")
CACHE_DIR = CARDS_DIR / "_filmstrip_cache"

WIDTH = 1920
HEIGHT = 1080
FPS = 30

# 3 条 35mm 水平电影胶卷长带几何参数：3*336 + 2*18 + 2*18 = 1080
STRIP_H = 336
RAIL_H = 34       # 上下胶片齿孔带高度
FRAME_S = 268     # 专辑封面正方形边长 (336 - 34*2)
FRAME_GAP = 16    # 帧间隔黑条宽度
CELL_W = FRAME_S + FRAME_GAP  # 284px
STRIP_YS = [18, 372, 726]


def load_all_covers() -> list[Path]:
    covers = []
    for i in range(1, 51):
        p = COVERS_DIR / f"cover_{i:02d}.jpg"
        if p.exists():
            covers.append(p)
    if not covers:
        raise FileNotFoundError(f"未在 {COVERS_DIR} 找到 cover_01.jpg ~ cover_50.jpg")
    return covers


def prepare_square_cover(path: Path, size: int) -> Image.Image:
    """居中裁切为正方形（微放大 1.05x 去扫描白边）并做轻微电影感色调平衡"""
    im = Image.open(path).convert("RGB")
    w, h = im.size
    m = int(min(w, h) / 1.05)
    im = im.crop(((w - m) // 2, (h - m) // 2, (w + m) // 2, (h + m) // 2))
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    # 微微提高一点对比度、稍微收一点过饱和，使胶片质感更统一
    im = ImageEnhance.Contrast(im).enhance(1.06)
    im = ImageEnhance.Color(im).enhance(0.92)
    return im


def build_filmstrip_png(cover_paths: list[Path], out_path: Path) -> int:
    """将一组专辑封面拼接为一条带逼真 35mm 齿孔与暗黑边框的水平电影胶卷 PNG，
    并在尾部复制前 8 帧实现无缝循环滚动。返回总像素宽度。"""
    # 尾部拼接 8 帧（8*284=2272 > 1920）保证 mod(x, loop_w) 无缝衔接
    loop_count = len(cover_paths)
    loop_w = loop_count * CELL_W
    pad_frames = 8
    total_frames = loop_count + pad_frames
    total_w = total_frames * CELL_W

    strip = Image.new("RGBA", (total_w, STRIP_H), (10, 11, 15, 255))
    draw = ImageDraw.Draw(strip)

    # 胶片上下细微边线反光
    draw.line([(0, 0), (total_w, 0)], fill=(255, 255, 255, 22), width=1)
    draw.line([(0, STRIP_H - 1), (total_w, STRIP_H - 1)], fill=(255, 255, 255, 22), width=1)

    # 绘制真实 35mm 电影胶片齿孔（上、下轨道）
    perf_w, perf_h = 22, 14
    perf_step = 44
    top_py = (RAIL_H - perf_h) // 2
    bot_py = STRIP_H - RAIL_H + (RAIL_H - perf_h) // 2
    for x in range(12, total_w, perf_step):
        # 齿孔微亮半透明圆角矩形（模拟背光穿透感）
        draw.rounded_rectangle(
            (x, top_py, x + perf_w, top_py + perf_h),
            radius=3,
            fill=(210, 218, 232, 74),
            outline=(255, 255, 255, 34),
            width=1,
        )
        draw.rounded_rectangle(
            (x, bot_py, x + perf_w, bot_py + perf_h),
            radius=3,
            fill=(210, 218, 232, 74),
            outline=(255, 255, 255, 34),
            width=1,
        )

    # 粘贴每一帧专辑封面
    cache_imgs = {}
    for idx in range(total_frames):
        p = cover_paths[idx % loop_count]
        if p not in cache_imgs:
            cache_imgs[p] = prepare_square_cover(p, FRAME_S)
        cov = cache_imgs[p]
        fx = idx * CELL_W + FRAME_GAP // 2
        fy = RAIL_H
        strip.paste(cov, (fx, fy))
        # 画格极细内描边，增强胶片帧边界质感
        draw.rectangle(
            (fx, fy, fx + FRAME_S - 1, fy + FRAME_S - 1),
            outline=(255, 255, 255, 38),
            width=1,
        )

    strip.convert("RGB").save(out_path, "PNG", optimize=False)
    return loop_w


def build_overlay_png(
    title: str,
    subtitle: str,
    kicker: str,
    theme: str,
    out_path: Path,
):
    """生成透明前景层：电影暗角 + 柔光遮罩 + 主题定制光晕 + 居中大气标题排版"""
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    cx, cy = WIDTH // 2, HEIGHT // 2

    # 1. 全局半透明深色柔光遮罩（压暗背景胶卷，保证标题高对比度又清晰透出飞驰封面）
    base_veil = Image.new("RGBA", (WIDTH, HEIGHT), (8, 10, 16, 152))
    img = Image.alpha_composite(img, base_veil)

    # 2. 四周电影暗角（Vignette）+ 中央横向暗带托起文字
    vig = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vig)
    vd.rectangle((0, 0, WIDTH, HEIGHT), fill=(4, 6, 10, 120))
    vd.ellipse((140, 20, WIDTH - 140, HEIGHT - 20), fill=(0, 0, 0, 0))
    vig = vig.filter(ImageFilter.GaussianBlur(radius=110))
    img = Image.alpha_composite(img, vig)

    # 中央柔光暗带（让标题区域稳重大气）
    band = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    bd.ellipse((cx - 880, cy - 260, cx + 880, cy + 260), fill=(6, 8, 14, 145))
    band = band.filter(ImageFilter.GaussianBlur(radius=95))
    img = Image.alpha_composite(img, band)

    # 3. 主题定制电影光晕
    themes = {
        "intro": {
            "glow_outer": (66, 98, 168, 72),
            "glow_inner": (160, 188, 255, 42),
            "kicker_col": (182, 202, 236, 225),
            "title_col": (255, 255, 255, 255),
            "sub_col": (214, 222, 236, 238),
            "line_col": (164, 186, 224, 150),
        },
        "top20": {
            "glow_outer": (56, 94, 146, 68),
            "glow_inner": (146, 186, 236, 38),
            "kicker_col": (172, 198, 230, 225),
            "title_col": (255, 255, 255, 255),
            "sub_col": (210, 218, 232, 235),
            "line_col": (150, 180, 216, 145),
        },
        "top10": {
            # 暖金色光晕
            "glow_outer": (196, 142, 48, 86),
            "glow_inner": (246, 206, 118, 52),
            "kicker_col": (238, 202, 126, 235),
            "title_col": (255, 248, 232, 255),
            "sub_col": (232, 220, 196, 235),
            "line_col": (230, 188, 102, 175),
        },
        "top3": {
            # 流金色光晕
            "glow_outer": (222, 164, 52, 104),
            "glow_inner": (255, 222, 132, 68),
            "kicker_col": (248, 214, 134, 242),
            "title_col": (255, 250, 234, 255),
            "sub_col": (240, 226, 196, 238),
            "line_col": (244, 204, 112, 195),
        },
        "no1": {
            # 璀璨金光晕
            "glow_outer": (238, 178, 56, 122),
            "glow_inner": (255, 236, 166, 86),
            "kicker_col": (255, 226, 146, 248),
            "title_col": (255, 252, 240, 255),
            "sub_col": (244, 232, 204, 245),
            "line_col": (252, 216, 128, 220),
        },
        "outro": {
            # 温暖星河琥珀柔光
            "glow_outer": (152, 116, 78, 78),
            "glow_inner": (224, 196, 162, 44),
            "kicker_col": (218, 202, 178, 228),
            "title_col": (255, 252, 246, 255),
            "sub_col": (222, 224, 232, 238),
            "line_col": (208, 186, 152, 165),
        },
    }
    cfg = themes[theme]

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((cx - 640, cy - 280, cx + 640, cy + 280), fill=cfg["glow_outer"])
    gd.ellipse((cx - 340, cy - 130, cx + 340, cy + 130), fill=cfg["glow_inner"])
    # 细长电影水平光束（Anamorphic Lens Flare）
    gd.ellipse((cx - 820, cy - 14, cx + 820, cy + 14), fill=cfg["glow_inner"])
    glow = glow.filter(ImageFilter.GaussianBlur(radius=85))
    img = Image.alpha_composite(img, glow)

    # 4. 居中大气标题排版
    f_kicker = load_font(22, bold=True)
    f_title = load_font(74 if len(title) <= 15 else 66, bold=True)
    f_sub = load_font(29, bold=False)

    draw = ImageDraw.Draw(img)

    has_sub = bool(subtitle.strip())
    y_title = cy - 64 if has_sub else cy - 38
    y_kicker = y_title - 54
    y_line = y_title + 96
    y_sub = y_line + 26

    # Kicker
    if kicker:
        kw, _ = _measure_spaced_text(draw, kicker, f_kicker, spacing=4)
        _draw_text_soft_shadow(
            img,
            (cx - kw // 2, y_kicker),
            kicker,
            font=f_kicker,
            fill=cfg["kicker_col"],
            shadow_alpha=155,
            shadow_offset=(0, 2),
            shadow_blur=6,
            spacing=4,
        )

    # 主标题
    tw, _ = _measure_spaced_text(draw, title, f_title, spacing=2)
    _draw_text_soft_shadow(
        img,
        (cx - tw // 2, y_title),
        title,
        font=f_title,
        fill=cfg["title_col"],
        shadow_alpha=200,
        shadow_offset=(0, 4),
        shadow_blur=12,
        spacing=2,
    )

    # 精致渐变细分隔线
    line_half = 160 if has_sub else 120
    draw = ImageDraw.Draw(img)
    r_c, g_c, b_c, a_c = cfg["line_col"]
    for dx in range(-line_half, line_half + 1):
        fade = 1.0 - (abs(dx) / line_half) ** 1.6
        alpha = int(a_c * fade)
        if alpha > 0:
            draw.point((cx + dx, y_line), fill=(r_c, g_c, b_c, alpha))
            draw.point((cx + dx, y_line + 1), fill=(r_c, g_c, b_c, alpha // 2))

    # 副标题
    if has_sub:
        sw, _ = _measure_spaced_text(draw, subtitle, f_sub, spacing=1)
        _draw_text_soft_shadow(
            img,
            (cx - sw // 2, y_sub),
            subtitle,
            font=f_sub,
            fill=cfg["sub_col"],
            shadow_alpha=165,
            shadow_offset=(0, 2),
            shadow_blur=8,
            spacing=1,
        )

    img.save(out_path, "PNG")


def render_card_video(
    strip_paths: list[Path],
    loop_ws: list[int],
    overlay_png: Path,
    out_mp4: Path,
    duration: float,
    speeds: tuple[float, float, float],
    offsets: tuple[float, float, float],
):
    """用 FFmpeg 合成 3 条双向视差滚动 35mm 电影胶卷 + 前景光晕大字标题 + 淡入淡出 + 静音轨"""
    fade_in = 0.55
    fade_out_d = 0.60
    fade_out_st = max(0.5, duration - fade_out_d)

    # 方向：上轨向左飞掠，中轨向右飞掠，下轨向左飞掠
    # 利用 mod(expr, loop_w) 在无缝循环宽度内丝滑滚动
    w0, w1, w2 = loop_ws
    s0, s1, s2 = speeds
    o0, o1, o2 = offsets

    x0_expr = f"mod({o0:.1f}+{s0:.1f}*t\\,{w0})"
    # 反向滚动（向右移动画面，相当于裁剪窗口向左移动）：加足够大的整数倍周期保证非负
    x1_expr = f"mod({w1}*20-{o1:.1f}-{s1:.1f}*t\\,{w1})"
    x2_expr = f"mod({o2:.1f}+{s2:.1f}*t\\,{w2})"

    filter_complex = (
        f"color=c=0x08090d:s={WIDTH}x{HEIGHT}:r={FPS}:d={duration:.2f}[base];"
        f"[0:v]crop={WIDTH}:{STRIP_H}:x='{x0_expr}':y=0[st0];"
        f"[1:v]crop={WIDTH}:{STRIP_H}:x='{x1_expr}':y=0[st1];"
        f"[2:v]crop={WIDTH}:{STRIP_H}:x='{x2_expr}':y=0[st2];"
        f"[base][st0]overlay=0:{STRIP_YS[0]}:shortest=1[b1];"
        f"[b1][st1]overlay=0:{STRIP_YS[1]}:shortest=1[b2];"
        f"[b2][st2]overlay=0:{STRIP_YS[2]}:shortest=1[bg];"
        f"[3:v]format=rgba,fade=t=in:st=0.20:d=0.60:alpha=1,fade=t=out:st={fade_out_st:.2f}:d={fade_out_d:.2f}:alpha=1[fg];"
        f"[bg][fg]overlay=0:0:shortest=1,"
        f"fade=t=in:st=0:d={fade_in:.2f},fade=t=out:st={fade_out_st:.2f}:d={fade_out_d:.2f},"
        f"format=yuv420p[vout]"
    )

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-loop", "1", "-r", str(FPS), "-t", f"{duration:.2f}", "-i", str(strip_paths[0]),
        "-loop", "1", "-r", str(FPS), "-t", f"{duration:.2f}", "-i", str(strip_paths[1]),
        "-loop", "1", "-r", str(FPS), "-t", f"{duration:.2f}", "-i", str(strip_paths[2]),
        "-loop", "1", "-r", str(FPS), "-t", f"{duration:.2f}", "-i", str(overlay_png),
        "-f", "lavfi", "-t", f"{duration:.2f}", "-i", "anullsrc=r=48000:cl=stereo",
        "-filter_complex", filter_complex,
        "-map", "[vout]", "-map", "4:a",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg 渲染 {out_mp4.name} 失败:\n{res.stderr}")


def main():
    CARDS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    covers = load_all_covers()
    print(f"Loaded {len(covers)} album covers from {COVERS_DIR}", flush=True)

    # 将全部 50 张专辑封面均匀交错分配到 3 条 35mm 电影胶卷长带（全部覆盖无遗漏）
    # Strip 0: 排名 1,4,7,... (17张)
    # Strip 1: 排名 2,5,8,... + 1 号冠军封面放前排突出展示 (18张)
    # Strip 2: 排名 3,6,9,... (16张)
    row0_covers = [covers[i] for i in range(0, len(covers), 3)]
    row1_covers = [covers[0]] + [covers[i] for i in range(1, len(covers), 3)]
    row2_covers = [covers[i] for i in range(2, len(covers), 3)]

    strip_paths = [
        CACHE_DIR / "filmstrip_row0.png",
        CACHE_DIR / "filmstrip_row1.png",
        CACHE_DIR / "filmstrip_row2.png",
    ]
    print("Building 3 horizontal 35mm filmstrip strips...", flush=True)
    loop_ws = [
        build_filmstrip_png(row0_covers, strip_paths[0]),
        build_filmstrip_png(row1_covers, strip_paths[1]),
        build_filmstrip_png(row2_covers, strip_paths[2]),
    ]
    print(f"Filmstrips ready, loop widths: {loop_ws}", flush=True)

    cards_spec = [
        {
            "filename": "intro.mp4",
            "duration": 5.0,
            "kicker": "2026 ANNUAL MUSIC MONTAGE",
            "title": "2026 年度歌单 TOP 50",
            "subtitle": "22,859 分钟 · 1,247 首 · 14 种语言 · 从 No.50 倒序启程",
            "theme": "intro",
            "speeds": (210.0, 175.0, 245.0),
            "offsets": (0.0, 420.0, 860.0),
        },
        {
            "filename": "top20.mp4",
            "duration": 3.0,
            "kicker": "CHAPTER · TOP 20",
            "title": "TOP 20 · 挚爱精选",
            "subtitle": "",
            "theme": "top20",
            "speeds": (235.0, 190.0, 260.0),
            "offsets": (950.0, 1400.0, 320.0),
        },
        {
            "filename": "top10.mp4",
            "duration": 3.2,
            "kicker": "CHAPTER · TOP 10",
            "title": "TOP 10 · 年度黄金十曲",
            "subtitle": "",
            "theme": "top10",
            "speeds": (220.0, 185.0, 250.0),
            "offsets": (1820.0, 2200.0, 1540.0),
        },
        {
            "filename": "top3.mp4",
            "duration": 3.2,
            "kicker": "CHAPTER · TOP 3",
            "title": "TOP 3 · 巅峰三强",
            "subtitle": "",
            "theme": "top3",
            "speeds": (200.0, 165.0, 230.0),
            "offsets": (2680.0, 3100.0, 2400.0),
        },
        {
            "filename": "no1.mp4",
            "duration": 3.8,
            "kicker": "2026 ANNUAL CHAMPION",
            "title": "NO.01 · 人造卫星情人",
            "subtitle": "卢凯彤 · 全年播放 104 遍 · 7 小时 41 分钟",
            "theme": "no1",
            "speeds": (180.0, 150.0, 205.0),
            "offsets": (3400.0, 200.0, 3100.0),
        },
        {
            "filename": "outro.mp4",
            "duration": 5.5,
            "kicker": "THE END · 2026",
            "title": "喜欢有始，也有始终",
            "subtitle": "2026 年度关键词「长情」 · ISFJ 守卫者 · @Sweetane摆啊糖",
            "theme": "outro",
            "speeds": (145.0, 120.0, 165.0),
            "offsets": (1200.0, 2600.0, 700.0),
        },
    ]

    for spec in cards_spec:
        ov_png = CACHE_DIR / f"overlay_{spec['filename'].replace('.mp4', '')}.png"
        out_mp4 = CARDS_DIR / spec["filename"]
        build_overlay_png(
            title=spec["title"],
            subtitle=spec["subtitle"],
            kicker=spec["kicker"],
            theme=spec["theme"],
            out_path=ov_png,
        )
        print(f"Rendering {spec['filename']} ({spec['duration']}s)...", flush=True)
        render_card_video(
            strip_paths=strip_paths,
            loop_ws=loop_ws,
            overlay_png=ov_png,
            out_mp4=out_mp4,
            duration=spec["duration"],
            speeds=spec["speeds"],
            offsets=spec["offsets"],
        )
        sz_mb = out_mp4.stat().st_size / (1024 * 1024)
        print(f"  [OK] {out_mp4} ({sz_mb:.2f} MB)", flush=True)

    print("\nAll 6 filmstrip card videos rendered successfully!", flush=True)


if __name__ == "__main__":
    main()
