import math
import re
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_CANDIDATES_BOLD = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\Dengb.ttf",
    r"C:\Windows\Fonts\simhei.ttf",
]
FONT_CANDIDATES_REG = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\Deng.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]

# AI 绘图（Nano Banana）生成的可拆分写实唱机部件目录（若存在则优先加载，不存在自动回退 4x 程序绘制）
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
TURNTBL_PLATTER_PNG = ASSETS_DIR / "turntable_platter.png"
TONEARM_BASE_PNG = ASSETS_DIR / "tonearm_base.png"
TONEARM_ARM_PNG = ASSETS_DIR / "tonearm_arm.png"
TURNTBL_META_JSON = ASSETS_DIR / "turntable_meta.json"

# MV 全屏模式左下角小黑胶坐标常量
SMALL_DISC_SIZE = 196
SMALL_DISC_X = 100
SMALL_DISC_Y = 826
SMALL_DISC_CX = SMALL_DISC_X + SMALL_DISC_SIZE // 2  # 198
SMALL_DISC_CY = SMALL_DISC_Y + SMALL_DISC_SIZE // 2  # 924

# 大黑胶展示模式左侧大黑胶坐标常量
LARGE_DISC_SIZE = 500
LARGE_DISC_X = 210
LARGE_DISC_Y = 290
LARGE_DISC_CX = LARGE_DISC_X + LARGE_DISC_SIZE // 2  # 460
LARGE_DISC_CY = LARGE_DISC_Y + LARGE_DISC_SIZE // 2  # 540


# 9:16 竖屏手机版（1080x1920）坐标常量
PORTRAIT_W = 1080
PORTRAIT_H = 1920
PORTRAIT_LARGE_DISC_SIZE = 520
PORTRAIT_LARGE_DISC_CX = 540
PORTRAIT_LARGE_DISC_CY = 420
PORTRAIT_LARGE_DISC_X = PORTRAIT_LARGE_DISC_CX - PORTRAIT_LARGE_DISC_SIZE // 2  # 280
PORTRAIT_LARGE_DISC_Y = PORTRAIT_LARGE_DISC_CY - PORTRAIT_LARGE_DISC_SIZE // 2  # 160

PORTRAIT_SMALL_DISC_SIZE = 180
PORTRAIT_SMALL_DISC_X = 72
PORTRAIT_SMALL_DISC_Y = 1230
PORTRAIT_SMALL_DISC_CX = PORTRAIT_SMALL_DISC_X + PORTRAIT_SMALL_DISC_SIZE // 2  # 162
PORTRAIT_SMALL_DISC_CY = PORTRAIT_SMALL_DISC_Y + PORTRAIT_SMALL_DISC_SIZE // 2  # 1320


def load_font(size: int, bold: bool = False):
    cands = FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES_REG
    for p in cands:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_text_soft_shadow(
    base: Image.Image,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    shadow_alpha: int = 165,
    shadow_offset: tuple[int, int] = (0, 3),
    shadow_blur: int = 7,
    letter_spacing: int = 0,
):
    w, h = base.size
    x, y = xy
    if letter_spacing == 0:
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((x + shadow_offset[0], y + shadow_offset[1]), text, font=font, fill=(0, 0, 0, shadow_alpha))
        sh = sh.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
        base.alpha_composite(sh)
        ImageDraw.Draw(base).text((x, y), text, font=font, fill=fill)
    else:
        sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        cx = x
        for ch in text:
            sd.text((cx + shadow_offset[0], y + shadow_offset[1]), ch, font=font, fill=(0, 0, 0, shadow_alpha))
            bb = sd.textbbox((0, 0), ch, font=font)
            cx += (bb[2] - bb[0]) + letter_spacing
        sh = sh.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
        base.alpha_composite(sh)
        d = ImageDraw.Draw(base)
        cx = x
        for ch in text:
            d.text((cx, y), ch, font=font, fill=fill)
            bb = d.textbbox((0, 0), ch, font=font)
            cx += (bb[2] - bb[0]) + letter_spacing


def _draw_top_left_rank(img: Image.Image, rank: int, total_songs: int = 50, show_rank: bool | None = None):
    if show_rank is None:
        show_rank = total_songs > 1
    if not show_rank:
        return
    f_rank = load_font(34, bold=True)
    _draw_text_soft_shadow(
        img, (64, 46), f"NO.{rank:02d}/{total_songs:02d}", font=f_rank,
        fill=(255, 255, 255, 245), shadow_alpha=175, shadow_offset=(0, 3), shadow_blur=8, letter_spacing=2
    )


def _draw_top_right_watermark(img: Image.Image, watermark_text: str = "", width: int = 1920):
    if not watermark_text or not watermark_text.strip():
        return
    f_mark = load_font(20, bold=False)
    d = ImageDraw.Draw(img)
    bb = d.textbbox((0, 0), watermark_text, font=f_mark)
    mw = bb[2] - bb[0]
    _draw_text_soft_shadow(
        img, (width - mw - 56, 48), watermark_text, font=f_mark,
        fill=(255, 255, 255, 138), shadow_alpha=120, shadow_offset=(0, 2), shadow_blur=4
    )


def _fit_title_font(draw, text: str, max_width: int, start_size: int = 52, min_size: int = 28):
    for sz in range(start_size, min_size - 1, -2):
        font = load_font(sz, bold=True)
        bb = draw.textbbox((0, 0), text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if tw <= max_width:
            return font, sz, tw, th
    font = load_font(min_size, bold=True)
    bb = draw.textbbox((0, 0), text, font=font)
    return font, min_size, bb[2] - bb[0], bb[3] - bb[1]


# ==============================================================================
# 发烧级拟物黑胶唱片盘面（物理微沟槽 + 曲目间隔暗环 + 精致纸贴 + 金属主轴）
# 注：静止的各向异性蝴蝶结高光单独画在前景层上，确保唱片转动时灯光反光真实静止！
# ==============================================================================
def make_vinyl_disc(cover_path: str, out_path: Path, size: int = SMALL_DISC_SIZE):
    """生成高清透明黑胶唱盘 PNG：优先使用 Nano Banana 摄影棚级写实盘面 assets/turntable_platter.png（含经典频闪点与真金属主轴），缺失则回退程序生成"""
    S = size * 2
    cx = cy = S / 2.0

    if TURNTBL_PLATTER_PNG.exists():
        import json as _json
        meta = _json.loads(TURNTBL_META_JSON.read_text(encoding="utf-8")) if TURNTBL_META_JSON.exists() else {}
        label_ratio = float(meta.get("platter_label_radius_ratio", 0.305))
        spindle_ratio = float(meta.get("platter_spindle_radius_ratio", 0.024))

        platter = Image.open(TURNTBL_PLATTER_PNG).convert("RGBA").resize((S, S), Image.Resampling.LANCZOS)
        img = platter.copy()
        draw = ImageDraw.Draw(img)

        # 居中贴入每首歌的高清圆形专辑封面（略微内缩盖住中心哑光纸贴区）
        cover_r = int(round(S * label_ratio * 0.50 * 2.0))  # 直径占比 = label_ratio * 2? 注意 ratio 是相对半径 S/2
        cover_r = int(round((S / 2.0) * (label_ratio * 1.12)))
        cover_d = cover_r * 2
        if cover_path and Path(cover_path).exists():
            cov = Image.open(cover_path).convert("RGBA")
            w, h = cov.size
            m = int(min(w, h) / 1.06)
            cov = cov.crop(((w - m) // 2, (h - m) // 2, (w + m) // 2, (h + m) // 2))
            cov = cov.resize((cover_d, cover_d), Image.Resampling.LANCZOS)
        else:
            cov = Image.new("RGBA", (cover_d, cover_d), (46, 50, 62, 255))

        cmask = Image.new("L", (cover_d, cover_d), 0)
        ImageDraw.Draw(cmask).ellipse((0, 0, cover_d, cover_d), fill=255)
        img.paste(cov, (int(cx) - cover_r, int(cy) - cover_r), cmask)

        # 纸贴压痕细边
        draw.ellipse((cx - cover_r, cy - cover_r, cx + cover_r, cy + cover_r), outline=(10, 10, 14, 210), width=3)
        draw.ellipse((cx - cover_r + 3, cy - cover_r + 3, cx + cover_r - 3, cy + cover_r - 3), outline=(255, 255, 255, 110), width=2)

        # 从原图正中心无损抠出超写实金属镜面主轴（Spindle）叠回封面正中央！
        sp_r = max(10, int(round((S / 2.0) * (spindle_ratio * 2.2))))
        sp_d = sp_r * 2
        sp_crop = platter.crop((int(cx) - sp_r, int(cy) - sp_r, int(cx) + sp_r, int(cy) + sp_r))
        sp_mask = Image.new("L", (sp_d, sp_d), 0)
        ImageDraw.Draw(sp_mask).ellipse((0, 0, sp_d, sp_d), fill=255)
        # 主轴周围轻微凹槽暗环
        draw.ellipse((cx - sp_r - 2, cy - sp_r - 2, cx + sp_r + 2, cy + sp_r + 2), outline=(0, 0, 0, 155), width=3)
        img.paste(sp_crop, (int(cx) - sp_r, int(cy) - sp_r), sp_mask)

        img = img.resize((size, size), Image.Resampling.LANCZOS)
        img.save(out_path, "PNG")
        return

    R = S * 0.468
    inner_r = R * 0.575  # 纸贴外半径（真实黑胶比例）
    lead_out_r = R * 0.625  # 尾音光滑区
    rim_in_r = R * 0.968

    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = xx - cx
    dy = yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    r_norm = r / R

    # 1. 基础黑胶炭黑盘面（极细微径向明暗 + 密集真实音轨微沟槽）
    # 多频正弦叠加模拟真实压制音轨的疏密与纹理起伏
    grooves = (
        0.50 * np.sin(r * (1.85 if size >= 300 else 1.45))
        + 0.30 * np.sin(r * (0.62 if size >= 300 else 0.52) + 1.1)
        + 0.20 * np.sin(r * 0.17)
    )
    # 几条真实黑胶的“曲目间隔光滑暗环”(track bands)
    track_bands = np.ones_like(r)
    for tb in [0.71, 0.81, 0.90]:
        band_dist = np.abs(r_norm - tb)
        track_bands *= np.where(band_dist < 0.008, 0.35, 1.0)

    in_groove_zone = (r >= lead_out_r) & (r <= rim_in_r)
    base_val = np.full_like(r, 15.0)
    # 音轨区微弱层次
    groove_mod = np.where(in_groove_zone, (grooves * 6.5 + 5.5) * track_bands, 0.0)
    # 外缘精密倒角反光
    rim_mod = np.where((r > rim_in_r) & (r <= R), 18.0 * np.exp(-((r_norm - 0.985) / 0.014) ** 2), 0.0)
    # 内圈尾音区光滑深黑
    lead_mod = np.where((r > inner_r) & (r < lead_out_r), -3.0, 0.0)

    val = np.clip(base_val + groove_mod + rim_mod + lead_mod, 8, 52)
    rgba = np.zeros((S, S, 4), dtype=np.uint8)
    rgba[..., 0] = val.astype(np.uint8)
    rgba[..., 1] = (val * 1.01).astype(np.uint8)
    rgba[..., 2] = np.clip(val * 1.08, 0, 255).astype(np.uint8)
    # 抗锯齿外边缘 alpha
    alpha = np.clip((R - r) * 1.6, 0.0, 1.0) * 255.0
    rgba[..., 3] = alpha.astype(np.uint8)

    img = Image.fromarray(rgba, mode="RGBA")
    draw = ImageDraw.Draw(img)

    # 2. 外缘极细金属银倒角线
    draw.ellipse((cx - R + 1, cy - R + 1, cx + R - 1, cy + R - 1), outline=(185, 192, 208, 95), width=2)

    # 3. 中央圆形高清专辑封面（Label 纸贴）
    cover_r = int(round(inner_r))
    cover_d = cover_r * 2
    if cover_path and Path(cover_path).exists():
        cov = Image.open(cover_path).convert("RGBA")
        w, h = cov.size
        m = int(min(w, h) / 1.06)
        cov = cov.crop(((w - m) // 2, (h - m) // 2, (w + m) // 2, (h + m) // 2))
        cov = cov.resize((cover_d, cover_d), Image.Resampling.LANCZOS)
    else:
        cov = Image.new("RGBA", (cover_d, cover_d), (50, 54, 66, 255))

    cmask = Image.new("L", (cover_d, cover_d), 0)
    ImageDraw.Draw(cmask).ellipse((0, 0, cover_d, cover_d), fill=255)
    img.paste(cov, (int(cx) - cover_r, int(cy) - cover_r), cmask)

    # 纸贴压痕细环（模拟真实唱片中心贴纸的凹凸边）
    draw.ellipse((cx - cover_r, cy - cover_r, cx + cover_r, cy + cover_r), outline=(12, 12, 16, 210), width=3)
    draw.ellipse((cx - cover_r + 3, cy - cover_r + 3, cx + cover_r - 3, cy + cover_r - 3), outline=(255, 255, 255, 125), width=2)

    # 4. 中心精密金属转轴孔（Spindle）
    hole_r = max(8, int(R * 0.078))
    # 纸贴凹槽阴影
    draw.ellipse((cx - hole_r - 6, cy - hole_r - 6, cx + hole_r + 6, cy + hole_r + 6), outline=(0, 0, 0, 140), width=3)
    # 金属轴套外圈
    draw.ellipse((cx - hole_r - 3, cy - hole_r - 3, cx + hole_r + 3, cy + hole_r + 3), fill=(195, 200, 210, 240))
    # 深黑轴孔 + 内部金属反光点
    draw.ellipse((cx - hole_r, cy - hole_r, cx + hole_r, cy + hole_r), fill=(16, 18, 22, 255))
    sp_r = max(3, int(hole_r * 0.42))
    draw.ellipse((cx - sp_r, cy - sp_r, cx + sp_r, cy + sp_r), fill=(150, 156, 168, 230))
    draw.ellipse((cx - sp_r + 1, cy - sp_r + 1, cx - sp_r + max(2, sp_r), cy - sp_r + max(2, sp_r)), fill=(240, 244, 252, 245))

    img = img.resize((size, size), Image.Resampling.LANCZOS)
    img.save(out_path, "PNG")


def _make_static_vinyl_sheen(disc_size: int) -> Image.Image:
    """
    生成物理真实的【静止各向异性蝴蝶结高光层 + 极微弱光学虹彩反光】。
    叠在旋转黑胶正上方：黑胶在下面转，灯光反光稳稳停在真实光照角度！
    """
    S = disc_size * 2
    cx = cy = S / 2.0
    R = S * 0.468
    inner_r = R * 0.585

    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    dx = xx - cx
    dy = yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    theta = np.arctan2(dy, dx)

    # 蝴蝶结双叶高光（主光方向约 -42° / 138°）
    a_diff = theta - math.radians(-42.0)
    # 宽柔主高光带 + 锐利中心高光芯
    lobe_wide = np.maximum(0.0, np.cos(2.0 * a_diff)) ** 4.0
    lobe_sharp = np.maximum(0.0, np.cos(2.0 * a_diff)) ** 18.0
    # 辅助柔和次反光（90° 偏移处极微弱环境光）
    lobe_fill = np.maximum(0.0, np.sin(2.0 * a_diff)) ** 8.0 * 0.14

    # 只落在黑胶音轨环带内（平滑边缘过渡）
    ring_mask = np.clip((r - inner_r) / 6.0, 0.0, 1.0) * np.clip((R - r) / 5.0, 0.0, 1.0)
    # 径向微弱沟槽闪烁纹理（让高光在音轨上更有丝绸拉丝感）
    micro_shimmer = 0.86 + 0.14 * np.sin(r * 1.35)

    intensity = (lobe_wide * 0.24 + lobe_sharp * 0.34 + lobe_fill) * ring_mask * micro_shimmer

    # 极克制的光学衍射冷暖微彩（高光边缘泛一丝蓝紫与暖金，像真实摄影棚黑胶）
    r_ch = np.clip(235 + 20 * np.sin(a_diff * 4.0 + 0.4), 0, 255)
    g_ch = np.clip(240 + 14 * np.sin(a_diff * 4.0 + 2.2), 0, 255)
    b_ch = np.clip(252 + 3 * np.sin(a_diff * 4.0 + 4.1), 0, 255)

    rgba = np.zeros((S, S, 4), dtype=np.uint8)
    rgba[..., 0] = r_ch.astype(np.uint8)
    rgba[..., 1] = g_ch.astype(np.uint8)
    rgba[..., 2] = b_ch.astype(np.uint8)
    rgba[..., 3] = np.clip(intensity * 255.0, 0, 165).astype(np.uint8)

    sheen = Image.fromarray(rgba, mode="RGBA").resize((disc_size, disc_size), Image.Resampling.LANCZOS)
    return sheen


# ==============================================================================
# 发烧级精密 S 形金属唱臂 + 万向轴承底座 + 流线型镂空唱头壳 + 指抬柄（4x 超采样）
# ==============================================================================
def _cubic_bezier(p0, p1, p2, p3, n=70):
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def _rot_pt(pt, pivot, rad):
    dx, dy = pt[0] - pivot[0], pt[1] - pivot[1]
    c, s = math.cos(rad), math.sin(rad)
    return (pivot[0] + dx * c - dy * s, pivot[1] + dx * s + dy * c)


def render_tonearm_layer(
    width: int,
    height: int,
    disc_cx: int,
    disc_cy: int,
    disc_size: int,
    angle_deg: float = 0.0,
    include_sheen: bool = True,
) -> Image.Image:
    """
    绘制发烧级 Technics 风格黑胶唱臂前景层 + 可选静止黑胶蝴蝶结高光层。
    - 优先加载 `assets/tonearm_base.png`（静止万向轴承底座+配重锤）与 `assets/tonearm_arm.png`（独立可绕支点旋转的 Nano Banana 写实 S 形唱臂与唱头）；
    - 若 `assets/` 中尚未生成 AI 写实透明部件，则自动无缝回退 4x 超采样程序绘制。
    angle_deg = 0.0：唱头稳稳压在黑胶音轨上；angle_deg = -26.0：唱臂优雅抬起归位。
    """
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    # 1. 静止各向异性蝴蝶结高光（叠在旋转黑胶正上方）
    if include_sheen:
        sheen = _make_static_vinyl_sheen(disc_size)
        canvas.alpha_composite(sheen, dest=(disc_cx - disc_size // 2, disc_cy - disc_size // 2))

    # 1.5 优先使用 Nano Banana 生成的可拆分摄影棚级写实部件（唱臂独立绕精确万向轴承支点旋转 + 底座稳稳压在支点上方）
    if TONEARM_BASE_PNG.exists() and TONEARM_ARM_PNG.exists():
        import json as _json
        meta = _json.loads(TURNTBL_META_JSON.read_text(encoding="utf-8")) if TURNTBL_META_JSON.exists() else {}
        arm_mx, arm_my = meta.get("arm_mount_ratio", [0.6913, 0.045])
        base_px, base_py = meta.get("base_pivot_ratio", [0.4988, 0.6745])

        sc = disc_size / 500.0
        R = disc_size * 0.468
        # 万向轴承在唱盘右上角的精确支点位置
        px = disc_cx + R + 42.0 * sc
        py = disc_cy - R + 32.0 * sc

        base_img = Image.open(TONEARM_BASE_PNG).convert("RGBA")
        arm_img = Image.open(TONEARM_ARM_PNG).convert("RGBA")

        # 按大黑胶标准尺寸缩放（大黑胶 500px 时：唱臂高 ~435px，底座宽 ~142px，严格真实 Technics SL-1200 比例）
        arm_h = max(70, int(round(438 * sc)))
        arm_w = max(20, int(round(arm_img.width * (arm_h / max(1, arm_img.height)))))
        arm_r = arm_img.resize((arm_w, arm_h), Image.Resampling.LANCZOS)

        base_w = max(32, int(round(142 * sc)))
        base_h = max(40, int(round(base_img.height * (base_w / max(1, base_img.width)))))
        base_r = base_img.resize((base_w, base_h), Image.Resampling.LANCZOS)

        # 将唱臂放到一块以安装轴心为绝对中心的临时画布上旋转（保证旋转时安装点 0 像素漂移！）
        mx_px = int(round(arm_w * arm_mx))
        my_px = int(round(arm_h * arm_my))
        pad_r = max(arm_w, arm_h) + 20
        piv_canvas = Image.new("RGBA", (pad_r * 2, pad_r * 2), (0, 0, 0, 0))
        piv_canvas.alpha_composite(arm_r, dest=(pad_r - mx_px, pad_r - my_px))
        # angle_deg=0 时默认校准 +14° 让金铜唱针稳稳扎进黑胶真实音轨区；angle_deg=-26 时向外完全抬离盘面
        play_calib_deg = 14.0
        arm_rot = piv_canvas.rotate(-(angle_deg + play_calib_deg), resample=Image.Resampling.BICUBIC, expand=False)

        # 为唱臂添加柔和立体悬空投影
        arm_alpha = arm_rot.getchannel("A")
        arm_sh = Image.new("RGBA", arm_rot.size, (0, 0, 0, 0))
        arm_sh.paste((0, 0, 0, 125), mask=arm_alpha)
        arm_sh = arm_sh.filter(ImageFilter.GaussianBlur(radius=max(2, int(round(7 * sc)))))

        # 精确贴合到全局画布（以 (px, py) 对齐 piv_canvas 中心 (pad_r, pad_r)）
        def paste_clamped(dst: Image.Image, src: Image.Image, dx: int, dy: int):
            sx0 = max(0, -dx)
            sy0 = max(0, -dy)
            sx1 = min(src.width, dst.width - dx)
            sy1 = min(src.height, dst.height - dy)
            if sx1 > sx0 and sy1 > sy0:
                dst.alpha_composite(src.crop((sx0, sy0, sx1, sy1)), dest=(max(0, dx), max(0, dy)))

        paste_clamped(canvas, arm_sh, int(round(px - pad_r + 10 * sc)), int(round(py - pad_r + 14 * sc)))
        paste_clamped(canvas, arm_rot, int(round(px - pad_r)), int(round(py - pad_r)))

        # 底座柔投影 + 底座本体精准压在万向轴承中心 (px, py) 上方（让唱臂仿佛从轴承真实穿出！）
        b_alpha = base_r.getchannel("A")
        b_sh = Image.new("RGBA", base_r.size, (0, 0, 0, 0))
        b_sh.paste((0, 0, 0, 145), mask=b_alpha)
        b_sh = b_sh.filter(ImageFilter.GaussianBlur(radius=max(2, int(round(8 * sc)))))
        bx = int(round(px - base_w * base_px))
        by = int(round(py - base_h * base_py))
        paste_clamped(canvas, b_sh, bx + int(round(6 * sc)), by + int(round(10 * sc)))
        paste_clamped(canvas, base_r, bx, by)
        return canvas

    # 2. 按唱盘尺寸比例计算精密几何参数
    sc = disc_size / 500.0  # 大黑胶=1.0，小黑胶≈0.392
    R = disc_size * 0.468
    px = disc_cx + R + 36.0 * sc
    py = disc_cy - R + 24.0 * sc
    pivot = (px, py)
    rad = math.radians(angle_deg)

    # S 形金属唱臂关键控制点（相对支点，angle=0 时优美弯曲切向搭在唱片外圈）
    p_tail = (px + 12.0 * sc, py - 66.0 * sc)  # 尾部配重杆端点
    p0 = (px, py)
    p1 = (px - 10.0 * sc, py + 115.0 * sc)
    p2 = (px + 4.0 * sc, py + 198.0 * sc)
    p3 = (disc_cx + R * 0.65, disc_cy + R * 0.30)  # 唱臂末端（连接唱头锁紧环）

    # 旋转所有动件点
    r_tail = _rot_pt(p_tail, pivot, rad)
    r_p0 = pivot
    r_p1 = _rot_pt(p1, pivot, rad)
    r_p2 = _rot_pt(p2, pivot, rad)
    r_p3 = _rot_pt(p3, pivot, rad)

    curve_pts = _cubic_bezier(r_p0, r_p1, r_p2, r_p3, n=64)
    # 末端切线方向（供精密唱头壳顺沿角度绘制）
    tx_v = curve_pts[-1][0] - curve_pts[-4][0]
    ty_v = curve_pts[-1][1] - curve_pts[-4][1]
    t_len = max(1e-5, math.hypot(tx_v, ty_v))
    ux, uy = tx_v / t_len, ty_v / t_len  # 沿唱臂前进单位向量
    nx, ny = -uy, ux  # 法向单位向量

    # 计算局部 4x 超采样边界框
    all_x = [p[0] for p in curve_pts] + [r_tail[0], px]
    all_y = [p[1] for p in curve_pts] + [r_tail[1], py]
    pad = int(math.ceil(95 * sc)) + 20
    lx0 = max(0, int(min(all_x)) - pad)
    ly0 = max(0, int(min(all_y)) - pad)
    lx1 = min(width, int(max(all_x)) + pad)
    ly1 = min(height, int(max(all_y)) + pad)
    bw, bh = lx1 - lx0, ly1 - ly0
    if bw <= 4 or bh <= 4:
        return canvas

    S = 4
    hi = Image.new("RGBA", (bw * S, bh * S), (0, 0, 0, 0))

    def T(pt):
        return ((pt[0] - lx0) * S, (pt[1] - ly0) * S)

    def draw_poly(draw_obj, pts, fill=None, outline=None, width_px=1):
        draw_obj.polygon([T(p) for p in pts], fill=fill, outline=outline)
        if outline and width_px > 1:
            tpts = [T(p) for p in pts]
            draw_obj.line(tpts + [tpts[0]], fill=outline, width=width_px)

    # 2a. 全局柔和投影层（唱臂悬空在唱片上方约 8px 的逼真立体投影）
    sh = Image.new("RGBA", (bw * S, bh * S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sh_dx, sh_dy = 10.0 * sc, 14.0 * sc
    sh_curve = [T((p[0] + sh_dx, p[1] + sh_dy)) for p in curve_pts]
    sd.line(sh_curve, fill=(0, 0, 0, 125), width=max(4, int(round(11.0 * sc * S))))
    # 唱头投影
    hs_tip = (r_p3[0] + ux * 52 * sc + sh_dx, r_p3[1] + uy * 52 * sc + sh_dy)
    sd.line([T((r_p3[0] + sh_dx, r_p3[1] + sh_dy)), T(hs_tip)], fill=(0, 0, 0, 130), width=max(6, int(round(24 * sc * S))))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=max(3, int(round(9 * sc * S * 0.45)))))
    hi = Image.alpha_composite(hi, sh)

    d = ImageDraw.Draw(hi)

    # 2b. 尾部配重杆 + 带刻度的圆柱形金属配重锤（Counterweight）
    d.line([T(r_tail), T(r_p0)], fill=(125, 130, 142, 245), width=max(3, int(round(8.5 * sc * S))))
    d.line([T(r_tail), T(r_p0)], fill=(215, 220, 232, 230), width=max(1, int(round(3.0 * sc * S))))
    # 配重锤块（位于尾部中段）
    cw_c = (r_p0[0] + (r_tail[0] - r_p0[0]) * 0.68, r_p0[1] + (r_tail[1] - r_p0[1]) * 0.68)
    cw_dx = r_tail[0] - r_p0[0]
    cw_dy = r_tail[1] - r_p0[1]
    cw_len = max(1e-5, math.hypot(cw_dx, cw_dy))
    cux, cuy = cw_dx / cw_len, cw_dy / cw_len
    cnx, cny = -cuy, cux
    cw_half_l, cw_half_w = 17.0 * sc, 14.5 * sc
    cw_poly = [
        (cw_c[0] - cux * cw_half_l - cnx * cw_half_w, cw_c[1] - cuy * cw_half_l - cny * cw_half_w),
        (cw_c[0] + cux * cw_half_l - cnx * cw_half_w, cw_c[1] + cuy * cw_half_l - cny * cw_half_w),
        (cw_c[0] + cux * cw_half_l + cnx * cw_half_w, cw_c[1] + cuy * cw_half_l + cny * cw_half_w),
        (cw_c[0] - cux * cw_half_l + cnx * cw_half_w, cw_c[1] - cuy * cw_half_l + cny * cw_half_w),
    ]
    draw_poly(d, cw_poly, fill=(56, 60, 70, 250), outline=(180, 188, 202, 220), width_px=max(1, int(round(1.5 * sc * S))))
    # 配重锤中央拉丝银环
    ring_l = 4.0 * sc
    cw_ring = [
        (cw_c[0] - cux * ring_l - cnx * cw_half_w, cw_c[1] - cuy * ring_l - cny * cw_half_w),
        (cw_c[0] + cux * ring_l - cnx * cw_half_w, cw_c[1] + cuy * ring_l - cny * cw_half_w),
        (cw_c[0] + cux * ring_l + cnx * cw_half_w, cw_c[1] + cuy * ring_l + cny * cw_half_w),
        (cw_c[0] - cux * ring_l + cnx * cw_half_w, cw_c[1] - cuy * ring_l + cny * cw_half_w),
    ]
    draw_poly(d, cw_ring, fill=(210, 216, 228, 240))

    # 2c. 精密多层级万向轴承底座（Gimbal Base，固定不动，极高工业质感）
    base_r = 40.0 * sc
    hpx, hpy = T(pivot)
    br = base_r * S
    # 外底暗环阴影
    d.ellipse((hpx - br * 1.12, hpy - br * 1.12, hpx + br * 1.12, hpy + br * 1.12), fill=(12, 14, 18, 195))
    # 金属外圈
    d.ellipse((hpx - br, hpy - br, hpx + br, hpy + br), fill=(36, 39, 46, 250), outline=(165, 172, 188, 225), width=max(2, int(round(2.5 * sc * S))))
    # 内部暗凹槽 + 银色倒角中环
    d.ellipse((hpx - br * 0.78, hpy - br * 0.78, hpx + br * 0.78, hpy + br * 0.78), fill=(22, 24, 30, 252), outline=(215, 220, 232, 210), width=max(1, int(round(1.8 * sc * S))))
    # 万向轴承中心十字桥与银帽
    d.ellipse((hpx - br * 0.44, hpy - br * 0.44, hpx + br * 0.44, hpy + br * 0.44), fill=(72, 76, 86, 252), outline=(228, 232, 242, 235), width=max(1, int(round(1.8 * sc * S))))
    d.ellipse((hpx - br * 0.19, hpy - br * 0.19, hpx + br * 0.19, hpy + br * 0.19), fill=(232, 236, 244, 255))
    # 右下小防滑旋钮（Anti-skate dial）
    ak_x, ak_y = hpx + br * 0.88, hpy + br * 0.62
    ak_r = br * 0.24
    d.ellipse((ak_x - ak_r, ak_y - ak_r, ak_x + ak_r, ak_y + ak_r), fill=(48, 52, 60, 245), outline=(195, 202, 215, 215), width=max(1, int(round(1.2 * sc * S))))

    # 2d. 镀铬 S 形圆柱金属唱臂管（3层叠画模拟圆柱高光）
    t_curve = [T(p) for p in curve_pts]
    # 底层深钢灰阴影侧
    d.line(t_curve, fill=(88, 94, 106, 252), width=max(4, int(round(10.0 * sc * S))), joint="curve")
    # 中层拉丝银管身
    d.line(t_curve, fill=(182, 190, 204, 252), width=max(3, int(round(6.6 * sc * S))), joint="curve")
    # 顶层镜面偏心高光带（沿曲线向左上方偏移 1.2px，瞬间立体！）
    hi_curve = [T((p[0] - 1.3 * sc, p[1] - 1.3 * sc)) for p in curve_pts]
    d.line(hi_curve, fill=(248, 250, 255, 245), width=max(1, int(round(2.3 * sc * S))), joint="curve")

    # 2e. 精密锁紧环（Collar）+ 流线斜切金属唱头壳（Headshell）+ 优雅指抬柄（Finger Lift）+ 唱头芯
    # 锁紧环（在 r_p3 处）
    col_l, col_w = 8.0 * sc, 7.5 * sc
    col_poly = [
        (r_p3[0] - ux * col_l - nx * col_w, r_p3[1] - uy * col_l - ny * col_w),
        (r_p3[0] + ux * col_l - nx * col_w, r_p3[1] + uy * col_l - ny * col_w),
        (r_p3[0] + ux * col_l + nx * col_w, r_p3[1] + uy * col_l + ny * col_w),
        (r_p3[0] - ux * col_l + nx * col_w, r_p3[1] - uy * col_l + ny * col_w),
    ]
    draw_poly(d, col_poly, fill=(198, 204, 216, 255), outline=(72, 76, 86, 230), width_px=max(1, int(round(1.2 * sc * S))))

    # 流线型斜切黑色阳极氧化铝唱头壳（绝不是正方形！前窄后宽带斜切肩部）
    hs_pts = [
        (r_p3[0] + ux * 6 * sc - nx * 9.5 * sc,  r_p3[1] + uy * 6 * sc - ny * 9.5 * sc),   # 后左肩
        (r_p3[0] + ux * 16 * sc - nx * 13.5 * sc, r_p3[1] + uy * 16 * sc - ny * 13.5 * sc), # 中左宽肩
        (r_p3[0] + ux * 54 * sc - nx * 11.5 * sc, r_p3[1] + uy * 54 * sc - ny * 11.5 * sc), # 前左斜角
        (r_p3[0] + ux * 60 * sc - nx * 7.0 * sc,  r_p3[1] + uy * 60 * sc - ny * 7.0 * sc),  # 前端左
        (r_p3[0] + ux * 60 * sc + nx * 7.0 * sc,  r_p3[1] + uy * 60 * sc + ny * 7.0 * sc),  # 前端右
        (r_p3[0] + ux * 54 * sc + nx * 11.5 * sc, r_p3[1] + uy * 54 * sc + ny * 11.5 * sc), # 前右斜角
        (r_p3[0] + ux * 16 * sc + nx * 13.5 * sc, r_p3[1] + uy * 16 * sc + ny * 13.5 * sc), # 中右宽肩
        (r_p3[0] + ux * 6 * sc + nx * 9.5 * sc,  r_p3[1] + uy * 6 * sc + ny * 9.5 * sc),   # 后右肩
    ]
    draw_poly(d, hs_pts, fill=(32, 35, 42, 255), outline=(196, 204, 218, 235), width_px=max(1, int(round(1.6 * sc * S))))

    # 唱头壳顶部高光斜面条 + 两颗精密微缩银色固定螺丝
    ridge_a = (r_p3[0] + ux * 16 * sc - nx * 4.5 * sc, r_p3[1] + uy * 16 * sc - ny * 4.5 * sc)
    ridge_b = (r_p3[0] + ux * 52 * sc - nx * 4.5 * sc, r_p3[1] + uy * 52 * sc - ny * 4.5 * sc)
    d.line([T(ridge_a), T(ridge_b)], fill=(120, 128, 144, 185), width=max(1, int(round(2.4 * sc * S))))
    for s_off in [-4.5, 4.5]:
        sc_pt = T((r_p3[0] + ux * 36 * sc + nx * s_off * sc, r_p3[1] + uy * 36 * sc + ny * s_off * sc))
        sr = max(2, int(round(2.6 * sc * S)))
        d.ellipse((sc_pt[0] - sr, sc_pt[1] - sr, sc_pt[0] + sr, sc_pt[1] + sr), fill=(224, 228, 238, 245))

    # 前端探出的精致金属唱头芯（深金/红铜点缀，一眼识别唱针质感！）
    cart_pts = [
        (r_p3[0] + ux * 58 * sc - nx * 5.0 * sc, r_p3[1] + uy * 58 * sc - ny * 5.0 * sc),
        (r_p3[0] + ux * 67 * sc - nx * 2.5 * sc, r_p3[1] + uy * 67 * sc - ny * 2.5 * sc),
        (r_p3[0] + ux * 67 * sc + nx * 2.5 * sc, r_p3[1] + uy * 67 * sc + ny * 2.5 * sc),
        (r_p3[0] + ux * 58 * sc + nx * 5.0 * sc, r_p3[1] + uy * 58 * sc + ny * 5.0 * sc),
    ]
    draw_poly(d, cart_pts, fill=(196, 154, 78, 255), outline=(245, 222, 165, 235), width_px=max(1, int(round(1.0 * sc * S))))

    # 侧面弯曲上翘的镀铬指抬柄（Finger Lift）
    fl0 = (r_p3[0] + ux * 40 * sc - nx * 11.0 * sc, r_p3[1] + uy * 40 * sc - ny * 11.0 * sc)
    fl1 = (r_p3[0] + ux * 45 * sc - nx * 24.0 * sc, r_p3[1] + uy * 45 * sc - ny * 24.0 * sc)
    fl2 = (r_p3[0] + ux * 56 * sc - nx * 31.0 * sc, r_p3[1] + uy * 56 * sc - ny * 31.0 * sc)
    fl_pts = [T(p) for p in _cubic_bezier(fl0, fl1, fl1, fl2, n=16)]
    d.line(fl_pts, fill=(215, 222, 234, 248), width=max(2, int(round(3.0 * sc * S))), joint="curve")

    lo = hi.resize((bw, bh), Image.Resampling.LANCZOS)
    canvas.alpha_composite(lo, dest=(lx0, ly0))
    return canvas


def calc_tracking_angles_deg(clip_start: float, clip_dur: float, song_dur: float) -> tuple[float, float]:
    """
    真实黑胶物理音轨追踪角度计算（纯本地数学公式，零 Token 消耗）：
    从歌曲 0%（最外圈音轨 +11°）到 100%（最内圈尾音区 +26°），唱臂随播放进度缓慢向圆心推进。
    返回 (start_deg, end_deg)。
    """
    sd = max(clip_start + clip_dur, float(song_dur or 0), 1.0)
    p0 = max(0.0, min(1.0, clip_start / sd))
    p1 = max(p0, min(1.0, (clip_start + clip_dur) / sd))
    outer_deg, inner_deg = 11.0, 26.0
    return (outer_deg + (inner_deg - outer_deg) * p0, outer_deg + (inner_deg - outer_deg) * p1)


def make_tonearm_tracking_parts(
    width: int,
    height: int,
    disc_cx: int,
    disc_cy: int,
    disc_size: int,
    arm_piv_out: Path,
    base_layer_out: Path,
) -> tuple[int, int, int] | None:
    """
    将 Nano Banana 写实唱臂拆分为供 FFmpeg 实时 rotate 追踪歌曲进度的两层：
    - arm_piv_out: 以旋转支点为绝对中心的正方形透明唱臂 PNG（含柔和投影，FFmpeg 直接 rotate=angle(t)）
    - base_layer_out: 1920x1080（或竖屏）静止万向轴承底座前景 PNG（叠在旋转唱臂上方）
    返回 (overlay_x, overlay_y, box_size)；若无写实资产返回 None。
    """
    if not (TONEARM_BASE_PNG.exists() and TONEARM_ARM_PNG.exists()):
        return None
    import json as _json
    meta = _json.loads(TURNTBL_META_JSON.read_text(encoding="utf-8")) if TURNTBL_META_JSON.exists() else {}
    arm_mx, arm_my = meta.get("arm_mount_ratio", [0.6913, 0.045])
    base_px, base_py = meta.get("base_pivot_ratio", [0.4988, 0.6745])

    sc = disc_size / 500.0
    R = disc_size * 0.468
    px = disc_cx + R + 42.0 * sc
    py = disc_cy - R + 32.0 * sc

    arm_img = Image.open(TONEARM_ARM_PNG).convert("RGBA")
    arm_h = max(70, int(round(438 * sc)))
    arm_w = max(20, int(round(arm_img.width * (arm_h / max(1, arm_img.height)))))
    arm_r = arm_img.resize((arm_w, arm_h), Image.Resampling.LANCZOS)

    mx_px = int(round(arm_w * arm_mx))
    my_px = int(round(arm_h * arm_my))
    half = max(arm_w, arm_h) + int(round(24 * sc))
    box = half * 2
    piv_canvas = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    # 轻微立体投影随唱臂一体绘制
    sh = Image.new("RGBA", arm_r.size, (0, 0, 0, 0))
    sh.paste((0, 0, 0, 115), mask=arm_r.getchannel("A"))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=max(2, int(round(6 * sc)))))
    piv_canvas.alpha_composite(sh, dest=(half - mx_px + int(round(8 * sc)), half - my_px + int(round(10 * sc))))
    piv_canvas.alpha_composite(arm_r, dest=(half - mx_px, half - my_px))
    piv_canvas.save(arm_piv_out, "PNG")

    # 静止底座前景层
    base_img = Image.open(TONEARM_BASE_PNG).convert("RGBA")
    base_w = max(32, int(round(142 * sc)))
    base_h = max(40, int(round(base_img.height * (base_w / max(1, base_img.width)))))
    base_r = base_img.resize((base_w, base_h), Image.Resampling.LANCZOS)

    base_canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    b_sh = Image.new("RGBA", base_r.size, (0, 0, 0, 0))
    b_sh.paste((0, 0, 0, 145), mask=base_r.getchannel("A"))
    b_sh = b_sh.filter(ImageFilter.GaussianBlur(radius=max(2, int(round(8 * sc)))))
    bx = int(round(px - base_w * base_px))
    by = int(round(py - base_h * base_py))

    def paste_clamped(dst, src, dx, dy):
        sx0, sy0 = max(0, -dx), max(0, -dy)
        sx1, sy1 = min(src.width, dst.width - dx), min(src.height, dst.height - dy)
        if sx1 > sx0 and sy1 > sy0:
            dst.alpha_composite(src.crop((sx0, sy0, sx1, sy1)), dest=(max(0, dx), max(0, dy)))

    paste_clamped(base_canvas, b_sh, bx + int(round(6 * sc)), by + int(round(10 * sc)))
    paste_clamped(base_canvas, base_r, bx, by)
    base_canvas.save(base_layer_out, "PNG")

    return (int(round(px - half)), int(round(py - half)), box)


def make_vinyl_shadow(
    out_path: Path,
    width: int = 1920,
    height: int = 1080,
    disc_size: int = SMALL_DISC_SIZE,
    disc_x: int = SMALL_DISC_X,
    disc_y: int = SMALL_DISC_Y,
):
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    cx = disc_x + disc_size // 2
    cy = disc_y + disc_size // 2
    r = int(disc_size * 0.475)
    sh = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse((cx - r - 6, cy - r + 5, cx + r + 8, cy + r + 16), fill=(0, 0, 0, 165))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=15))
    img = Image.alpha_composite(img, sh)
    img.save(out_path, "PNG")


def make_vinyl_shadow_and_arm(
    out_path: Path,
    width: int = 1920,
    height: int = 1080,
    disc_size: int = SMALL_DISC_SIZE,
    disc_x: int = SMALL_DISC_X,
    disc_y: int = SMALL_DISC_Y,
):
    """生成左下角小黑胶的【静止蝴蝶结反光 + 精密 S 形金属唱臂与流线唱头】前景"""
    cx = disc_x + disc_size // 2
    cy = disc_y + disc_size // 2
    img = render_tonearm_layer(width, height, cx, cy, disc_size, angle_deg=0.0, include_sheen=True)
    img.save(out_path, "PNG")


def make_vinyl_arm_large(out_path: Path, width: int = 1920, height: int = 1080):
    """生成模式B左侧 500px 大黑胶的【静止蝴蝶结反光 + 发烧级精密 S 形金属唱臂与流线唱头】前景"""
    img = render_tonearm_layer(width, height, LARGE_DISC_CX, LARGE_DISC_CY, LARGE_DISC_SIZE, angle_deg=0.0, include_sheen=True)
    img.save(out_path, "PNG")


def _format_artist_album(draw, artist: str, album: str, f_artist, f_album, max_w: int) -> tuple[str, str]:
    """
    组合歌手名与可选专辑名（歌手名 · 专辑名），严格防超宽撞到右侧歌词：
    1. 完整放得下：保留 `歌手名` + `  ·  专辑名`；
    2. 超宽但截断后仍有足够信息：将专辑名优雅截断为 `...`；
    3. 空间极其紧张（歌手名本身已接近上限）：自动隐藏专辑名仅保歌手名。
    """
    artist = (artist or "").strip()
    album = (album or "").strip()
    if not album:
        return artist, ""
    aw = draw.textbbox((0, 0), artist, font=f_artist)[2]
    sep = "  ·  "
    full_alb = sep + album
    alw = draw.textbbox((0, 0), full_alb, font=f_album)[2]
    if aw + alw <= max_w:
        return artist, full_alb
    # 尝试优雅截断专辑名
    avail = max_w - aw
    if avail < 120:
        return artist, ""
    cur = album
    while len(cur) > 3:
        cur = cur[:-1].rstrip()
        cand = sep + cur + "…"
        if draw.textbbox((0, 0), cand, font=f_album)[2] <= avail:
            return artist, cand
    return artist, ""


def make_song_overlay(
    song: dict,
    out_path: Path,
    width: int = 1920,
    height: int = 1080,
    total_songs: int = 50,
    show_rank: bool | None = None,
    watermark_text: str = "",
):
    """MV 全屏模式前景 UI：左上角极简 NO.XX/NN（单曲自动隐藏）+ 可选水印 + 左下角精密唱机右侧歌名与歌手名"""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 底部轻柔黑渐变遮罩（高度 310px）
    grad_h = 310
    grad_start = height - grad_h
    for y in range(grad_start, height):
        t = (y - grad_start) / grad_h
        alpha = int(214 * (t ** 1.55))
        draw.line([(0, y), (width, y)], fill=(8, 10, 14, alpha))

    # 顶部极轻压暗（仅在有角标或水印时添加）
    if (show_rank is True or (show_rank is None and total_songs > 1)) or watermark_text:
        top_h = 120
        for y in range(0, top_h):
            t = 1.0 - y / top_h
            alpha = int(76 * (t ** 1.6))
            draw.line([(0, y), (width, y)], fill=(8, 10, 14, alpha))

    _draw_top_left_rank(img, int(song.get("rank", 1)), total_songs=total_songs, show_rank=show_rank)
    _draw_top_right_watermark(img, watermark_text=watermark_text, width=width)

    # 小黑胶占据 x=100..296，精密轴承底座延展至 ~328，文字从 x=346 开始留足精致呼吸间距
    title = str(song.get("title") or "").strip()
    artist = str(song.get("artist") or "").strip()
    text_x = 346
    # 自动按歌名长度识别紧凑型长歌名（如含 feat. 或超长拉丁歌名），彻底杜绝与右下角大歌词重叠！
    is_long_title = len(title) >= 22 or "(feat." in title.lower()
    if song.get("show_lyrics") and is_long_title:
        max_text_w = 430
        start_sz = 38
    elif song.get("show_lyrics"):
        max_text_w = 540
        start_sz = 50
    else:
        max_text_w = width - text_x - 84
        start_sz = 52

    m_paren = re.search(r"\s*(\([^)]+\))\s*$", title)
    main_title = title[:m_paren.start()].strip() if m_paren else title
    sub_paren = m_paren.group(1) if m_paren else ""

    draw = ImageDraw.Draw(img)
    paren_sz = 21 if (song.get("show_lyrics") and is_long_title) else 25
    f_paren = load_font(paren_sz, bold=False)
    paren_w = 0
    if sub_paren:
        pb = draw.textbbox((0, 0), sub_paren, font=f_paren)
        paren_w = (pb[2] - pb[0]) + 10

    f_title, tsize, main_w, th = _fit_title_font(
        draw, main_title, max_width=max(220, max_text_w - paren_w), start_size=start_sz, min_size=26
    )
    f_artist = load_font(24 if (song.get("show_lyrics") and is_long_title) else 26, bold=False)

    y_title = 866 + max(0, (50 - tsize) // 2)
    _draw_text_soft_shadow(
        img, (text_x, y_title), main_title, font=f_title,
        fill=(255, 255, 255, 255), shadow_alpha=180, shadow_offset=(0, 3), shadow_blur=8
    )
    if sub_paren:
        _draw_text_soft_shadow(
            img, (text_x + main_w + 10, y_title + max(0, tsize - paren_sz - 2)), sub_paren, font=f_paren,
            fill=(212, 220, 232, 228), shadow_alpha=155, shadow_offset=(0, 2), shadow_blur=6
        )

    y_artist = y_title + tsize + 14
    album = str(song.get("album") or "").strip()
    f_album = load_font(20 if (song.get("show_lyrics") and is_long_title) else 22, bold=False)
    art_txt, alb_txt = _format_artist_album(draw, artist, album, f_artist, f_album, max_text_w)
    _draw_text_soft_shadow(
        img, (text_x, y_artist), art_txt, font=f_artist,
        fill=(220, 226, 236, 240), shadow_alpha=155, shadow_offset=(0, 2), shadow_blur=6
    )
    if alb_txt:
        aw = draw.textbbox((0, 0), art_txt, font=f_artist)[2]
        _draw_text_soft_shadow(
            img, (text_x + aw, y_artist + 3), alb_txt, font=f_album,
            fill=(182, 192, 208, 205), shadow_alpha=135, shadow_offset=(0, 2), shadow_blur=5
        )

    img.save(out_path, "PNG")


def make_vinyl_showcase_bg(
    song: dict,
    cover_path: str,
    out_path: Path,
    width: int = 1920,
    height: int = 1080,
    total_songs: int = 50,
    show_rank: bool | None = None,
    watermark_text: str = "",
):
    """模式B（纯封面曲目，16:9 横屏）：全屏模糊专辑封面氛围底图 + 左侧 500px 唱盘柔阴影 + 右侧大歌名/歌手/极细分隔线"""
    if cover_path and Path(cover_path).exists():
        cov = Image.open(cover_path).convert("RGB")
        cw, ch = cov.size
        scale = max(width / cw, height / ch)
        nw, nh = int(cw * scale), int(ch * scale)
        cov = cov.resize((nw, nh), Image.Resampling.LANCZOS)
        x0 = (nw - width) // 2
        y0 = (nh - height) // 2
        bg = cov.crop((x0, y0, x0 + width, y0 + height))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=46))
    else:
        bg = Image.new("RGB", (width, height), (22, 26, 36))

    bg = bg.convert("RGBA")
    dark = Image.new("RGBA", (width, height), (10, 12, 18, 158))
    bg = Image.alpha_composite(bg, dark)

    vig = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vig)
    vd.rectangle((0, 0, width, height), fill=(0, 0, 0, 92))
    vd.ellipse((140, -60, width - 140, height + 60), fill=(0, 0, 0, 0))
    vig = vig.filter(ImageFilter.GaussianBlur(radius=110))
    bg = Image.alpha_composite(bg, vig)

    _draw_top_left_rank(bg, int(song.get("rank", 1)), total_songs=total_songs, show_rank=show_rank)
    _draw_top_right_watermark(bg, watermark_text=watermark_text, width=width)

    # 左侧 500px 唱盘深邃立体底阴影 + 轻微转盘金属托盘暗环（Platter Rim）
    cx, cy = LARGE_DISC_CX, LARGE_DISC_CY
    r = int(LARGE_DISC_SIZE * 0.472)
    sh = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse((cx - r - 18, cy - r + 12, cx + r + 18, cy + r + 36), fill=(0, 0, 0, 190))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=30))
    bg = Image.alpha_composite(bg, sh)

    # 仅在没有写实频闪盘面资产时绘制程序铝合金托盘边缘
    if not TURNTBL_PLATTER_PNG.exists():
        pl = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        pld = ImageDraw.Draw(pl)
        pr = r + 6
        pld.ellipse((cx - pr, cy - pr, cx + pr, cy + pr), fill=(32, 35, 42, 220), outline=(175, 182, 198, 165), width=3)
        bg = Image.alpha_composite(bg, pl)

    # 右侧歌名/歌手/极细分隔线
    rx = 840
    max_right_w = 1780 - rx
    title = str(song.get("title") or "").strip()
    artist = str(song.get("artist") or "").strip()
    draw = ImageDraw.Draw(bg)
    f_title, tsize, _, _ = _fit_title_font(draw, title, max_width=max_right_w, start_size=58, min_size=34)
    f_artist = load_font(30, bold=False)

    y_title = 216
    _draw_text_soft_shadow(
        bg, (rx, y_title), title, font=f_title,
        fill=(255, 255, 255, 255), shadow_alpha=170, shadow_offset=(0, 3), shadow_blur=8
    )
    y_artist = y_title + tsize + 16
    album = str(song.get("album") or "").strip()
    f_album = load_font(24, bold=False)
    art_txt, alb_txt = _format_artist_album(draw, artist, album, f_artist, f_album, max_right_w)
    _draw_text_soft_shadow(
        bg, (rx, y_artist), art_txt, font=f_artist,
        fill=(220, 226, 236, 240), shadow_alpha=150, shadow_offset=(0, 2), shadow_blur=6
    )
    if alb_txt:
        aw = draw.textbbox((0, 0), art_txt, font=f_artist)[2]
        _draw_text_soft_shadow(
            bg, (rx + aw, y_artist + 5), alb_txt, font=f_album,
            fill=(182, 192, 208, 205), shadow_alpha=130, shadow_offset=(0, 2), shadow_blur=5
        )
    # 极简留白：歌名/歌手下方不加横贯长直线

    bg.convert("RGB").save(out_path, "PNG")


# ==============================================================================
# 9:16 竖屏手机版自适应模板（1080×1920，小红书 / 抖音 / B站竖屏直出）
# ==============================================================================
def make_vinyl_arm_large_portrait(out_path: Path):
    """9:16 竖屏上方居中 520px 大黑胶的【静止蝴蝶结高光 + 精密 S 形唱臂】前景"""
    img = render_tonearm_layer(
        PORTRAIT_W, PORTRAIT_H,
        PORTRAIT_LARGE_DISC_CX, PORTRAIT_LARGE_DISC_CY, PORTRAIT_LARGE_DISC_SIZE,
        angle_deg=0.0, include_sheen=True
    )
    img.save(out_path, "PNG")


def make_vinyl_arm_small_portrait(out_path: Path):
    """9:16 竖屏 MV 模式小黑胶前景"""
    img = render_tonearm_layer(
        PORTRAIT_W, PORTRAIT_H,
        PORTRAIT_SMALL_DISC_CX, PORTRAIT_SMALL_DISC_CY, PORTRAIT_SMALL_DISC_SIZE,
        angle_deg=0.0, include_sheen=True
    )
    img.save(out_path, "PNG")


def make_vinyl_showcase_bg_portrait(
    song: dict,
    cover_path: str,
    out_path: Path,
    total_songs: int = 1,
    show_rank: bool | None = None,
    watermark_text: str = "",
):
    """9:16 竖屏纯黑胶模式：全屏模糊专辑封面 + 上方居中 520px 唱盘 + 中间居中歌名/歌手/分隔线 + 下方大片滚动歌词区"""
    W, H = PORTRAIT_W, PORTRAIT_H
    if cover_path and Path(cover_path).exists():
        cov = Image.open(cover_path).convert("RGB")
        cw, ch = cov.size
        scale = max(W / cw, H / ch)
        nw, nh = int(cw * scale), int(ch * scale)
        cov = cov.resize((nw, nh), Image.Resampling.LANCZOS)
        bg = cov.crop(((nw - W) // 2, (nh - H) // 2, (nw - W) // 2 + W, (nh - H) // 2 + H))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=52))
    else:
        bg = Image.new("RGB", (W, H), (22, 26, 36))

    bg = bg.convert("RGBA")
    bg = Image.alpha_composite(bg, Image.new("RGBA", (W, H), (10, 12, 18, 162)))

    _draw_top_left_rank(bg, int(song.get("rank", 1)), total_songs=total_songs, show_rank=show_rank)
    _draw_top_right_watermark(bg, watermark_text=watermark_text, width=W)

    cx, cy = PORTRAIT_LARGE_DISC_CX, PORTRAIT_LARGE_DISC_CY
    r = int(PORTRAIT_LARGE_DISC_SIZE * 0.472)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse((cx - r - 18, cy - r + 14, cx + r + 18, cy + r + 38), fill=(0, 0, 0, 195))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=30))
    bg = Image.alpha_composite(bg, sh)

    pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pr = r + 6
    ImageDraw.Draw(pl).ellipse((cx - pr, cy - pr, cx + pr, cy + pr), fill=(32, 35, 42, 220), outline=(175, 182, 198, 165), width=3)
    bg = Image.alpha_composite(bg, pl)

    # 居中歌名与歌手/专辑（y=740 附近，为下方大片居中滚动歌词留足黄金空间）
    title = str(song.get("title") or "").strip()
    artist = str(song.get("artist") or "").strip()
    album = str(song.get("album") or "").strip()
    draw = ImageDraw.Draw(bg)
    f_title, tsize, tw, _ = _fit_title_font(draw, title, max_width=920, start_size=58, min_size=34)
    f_artist = load_font(30, bold=False)
    f_album = load_font(24, bold=False)
    art_txt, alb_txt = _format_artist_album(draw, artist, album, f_artist, f_album, 920)
    aw = draw.textbbox((0, 0), art_txt, font=f_artist)[2]
    alw = draw.textbbox((0, 0), alb_txt, font=f_album)[2] if alb_txt else 0
    total_sub_w = aw + alw

    y_title = 740
    _draw_text_soft_shadow(bg, ((W - tw) // 2, y_title), title, font=f_title, fill=(255, 255, 255, 255), shadow_alpha=175, shadow_blur=8)
    y_artist = y_title + tsize + 14
    sx = (W - total_sub_w) // 2
    _draw_text_soft_shadow(bg, (sx, y_artist), art_txt, font=f_artist, fill=(220, 226, 236, 240), shadow_alpha=150, shadow_blur=6)
    if alb_txt:
        _draw_text_soft_shadow(bg, (sx + aw, y_artist + 5), alb_txt, font=f_album, fill=(182, 192, 208, 205), shadow_alpha=130, shadow_blur=5)
    # 极简留白：歌名/歌手下方不加横贯长直线

    bg.convert("RGB").save(out_path, "PNG")


def make_song_overlay_portrait(
    song: dict,
    out_path: Path,
    total_songs: int = 1,
    show_rank: bool | None = None,
    watermark_text: str = "",
):
    """9:16 竖屏 MV 模式前景 UI：居中 MV 下方配小黑胶 + 歌名/歌手，最下方留给大号居中双语歌词"""
    W, H = PORTRAIT_W, PORTRAIT_H
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _draw_top_left_rank(img, int(song.get("rank", 1)), total_songs=total_songs, show_rank=show_rank)
    _draw_top_right_watermark(img, watermark_text=watermark_text, width=W)

    title = str(song.get("title") or "").strip()
    artist = str(song.get("artist") or "").strip()
    tx = PORTRAIT_SMALL_DISC_X + PORTRAIT_SMALL_DISC_SIZE + 54
    draw = ImageDraw.Draw(img)
    f_title, tsize, _, _ = _fit_title_font(draw, title, max_width=W - tx - 72, start_size=46, min_size=28)
    f_artist = load_font(26, bold=False)

    y_title = PORTRAIT_SMALL_DISC_CY - 48
    _draw_text_soft_shadow(img, (tx, y_title), title, font=f_title, fill=(255, 255, 255, 255), shadow_alpha=180, shadow_blur=8)
    _draw_text_soft_shadow(img, (tx, y_title + tsize + 12), artist, font=f_artist, fill=(220, 226, 236, 240), shadow_alpha=155, shadow_blur=6)
    img.save(out_path, "PNG")
