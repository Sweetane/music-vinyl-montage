import math
import subprocess
import sys
from pathlib import Path
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from ui_renderer import (
    LARGE_DISC_CX,
    LARGE_DISC_CY,
    LARGE_DISC_SIZE,
    LARGE_DISC_X,
    LARGE_DISC_Y,
    render_tonearm_layer,
    _make_static_vinyl_sheen,
)

TMP_ROOT = Path(r"E:\antigravity\tmp\qq_mv_montage")
UI_DIR = TMP_ROOT / "ui_cache_v4"


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_in_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t ** 3


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def make_vinyl_swap_video(rank_from: int, rank_to: int, out_mp4: Path, duration: float = 2.4, ui_dir: Path | None = None):
    """
    发烧级精密 S 形唱臂【黑胶抬针换碟过场动画】（2.4 秒，30fps，1080p，零重影首尾衔接）：
      0.00s - 0.12s: 保持 0° 压盘态平稳承接前一首黑胶尾帧（避免过渡重影）
      0.12s - 0.52s: 精密 S 形金属唱臂绕万向轴承优雅抬起 26°，旧唱片减速停转
      0.52s - 1.08s: 旧黑胶加速向左飞出，背景氛围平滑溶叠至新专辑
      1.08s - 1.78s: 新黑胶从左侧优雅减速飞入落定到铝合金转盘中心
      1.78s - 2.22s: 精密 S 形金属唱臂优雅压回新唱片沟槽，新黑胶加速启转
      2.22s - 2.40s: 唱臂稳稳停在 0° 盘面且唱片已匀速旋转，无缝衔接下一首黑胶首帧（彻底杜绝唱针重影！）
    """
    ud = Path(ui_dir) if ui_dir else UI_DIR
    bg_a_p = ud / f"vinyl_bg_l_{rank_from:02d}.png"
    if not bg_a_p.exists():
        bg_a_p = ud / f"vinyl_bg_{rank_from:02d}.png"
    bg_b_p = ud / f"vinyl_bg_l_{rank_to:02d}.png"
    if not bg_b_p.exists():
        bg_b_p = ud / f"vinyl_bg_{rank_to:02d}.png"
    disc_a_p = ud / f"vinyl_lg_l_{rank_from:02d}.png"
    if not disc_a_p.exists():
        disc_a_p = ud / f"vinyl_lg_{rank_from:02d}.png"
    disc_b_p = ud / f"vinyl_lg_l_{rank_to:02d}.png"
    if not disc_b_p.exists():
        disc_b_p = ud / f"vinyl_lg_{rank_to:02d}.png"

    bg_a = Image.open(bg_a_p).convert("RGBA")
    bg_b = Image.open(bg_b_p).convert("RGBA")
    disc_a = Image.open(disc_a_p).convert("RGBA")
    disc_b = Image.open(disc_b_p).convert("RGBA")
    sheen_lg = _make_static_vinyl_sheen(LARGE_DISC_SIZE)

    W, H = 1920, 1080
    FPS = 30
    total_frames = int(round(duration * FPS))

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
        "-f", "lavfi", "-t", f"{duration:.2f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    # 缓存完全抬起态与 0° 落盘态唱臂（无高光，高光随唱片贴合）
    arm_rest = render_tonearm_layer(W, H, LARGE_DISC_CX, LARGE_DISC_CY, LARGE_DISC_SIZE, angle_deg=-26.0, include_sheen=False)
    arm_play = render_tonearm_layer(W, H, LARGE_DISC_CX, LARGE_DISC_CY, LARGE_DISC_SIZE, angle_deg=0.0, include_sheen=False)

    def paste_disc_with_sheen(frame: Image.Image, d_img: Image.Image, dx: int):
        if dx <= -LARGE_DISC_SIZE or dx >= W:
            return
        src_x = max(0, -dx)
        dst_x = max(0, dx)
        crop_d = d_img.crop((src_x, 0, LARGE_DISC_SIZE, LARGE_DISC_SIZE))
        crop_s = sheen_lg.crop((src_x, 0, LARGE_DISC_SIZE, LARGE_DISC_SIZE))
        frame.alpha_composite(crop_d, dest=(dst_x, LARGE_DISC_Y))
        frame.alpha_composite(crop_s, dest=(dst_x, LARGE_DISC_Y))

    for fidx in range(total_frames):
        t = fidx / FPS

        if t <= 0.52:
            frame = bg_a.copy()
        elif t >= 1.68:
            frame = bg_b.copy()
        else:
            bp = ease_in_out_cubic((t - 0.52) / 1.16)
            frame = Image.blend(bg_a, bg_b, bp)

        if t < 0.12:
            # 阶段 0：0° 压盘平稳承接上一首黑胶（零重影）
            ang = -(22.5 * t)
            d_img = disc_a.rotate(ang, resample=Image.Resampling.BICUBIC, expand=False)
            paste_disc_with_sheen(frame, d_img, LARGE_DISC_X)
            frame.alpha_composite(arm_play)

        elif t < 0.52:
            # 阶段 1：唱臂优雅抬起 26°，旧唱片减速停转
            p = (t - 0.12) / 0.40
            ang = -(22.5 * 0.12 + 22.5 * 0.40 * (p - 0.5 * p * p))
            d_img = disc_a.rotate(ang, resample=Image.Resampling.BICUBIC, expand=False)
            paste_disc_with_sheen(frame, d_img, LARGE_DISC_X)
            arm = render_tonearm_layer(W, H, LARGE_DISC_CX, LARGE_DISC_CY, LARGE_DISC_SIZE, angle_deg=-26.0 * ease_out_cubic(p), include_sheen=False)
            frame.alpha_composite(arm)

        elif t < 1.08:
            # 阶段 2：旧唱片加速向左飞出
            p = ease_in_cubic((t - 0.52) / 0.56)
            dx = int(round(LARGE_DISC_X - p * 820))
            ang = -(22.5 * 0.32) + p * 18.0
            d_img = disc_a.rotate(ang, resample=Image.Resampling.BICUBIC, expand=False)
            paste_disc_with_sheen(frame, d_img, dx)
            frame.alpha_composite(arm_rest)

        elif t < 1.78:
            # 阶段 3：新唱片从左侧优雅减速飞入落盘
            p = ease_out_cubic((t - 1.08) / 0.70)
            dx = int(round(-560 + p * (LARGE_DISC_X + 560)))
            ang = (1.0 - p) * -28.0
            d_img = disc_b.rotate(ang, resample=Image.Resampling.BICUBIC, expand=False)
            paste_disc_with_sheen(frame, d_img, dx)
            frame.alpha_composite(arm_rest)

        elif t < 2.22:
            # 阶段 4：唱臂优雅压回 0° 沟槽，新唱片平滑加速启转
            p = (t - 1.78) / 0.44
            ang = -(22.5 * 0.44 * 0.5 * p * p)
            d_img = disc_b.rotate(ang, resample=Image.Resampling.BICUBIC, expand=False)
            paste_disc_with_sheen(frame, d_img, LARGE_DISC_X)
            arm = render_tonearm_layer(W, H, LARGE_DISC_CX, LARGE_DISC_CY, LARGE_DISC_SIZE, angle_deg=-26.0 * (1.0 - ease_in_out_cubic(p)), include_sheen=False)
            frame.alpha_composite(arm)

        else:
            # 阶段 5：唱臂稳稳停在 0° 盘面且唱片匀速转动，无缝衔接下一首黑胶（彻底消除重影！）
            dt = t - 2.22
            ang = -(22.5 * 0.22 + 22.5 * dt)
            d_img = disc_b.rotate(ang, resample=Image.Resampling.BICUBIC, expand=False)
            paste_disc_with_sheen(frame, d_img, LARGE_DISC_X)
            frame.alpha_composite(arm_play)

        proc.stdin.write(frame.convert("RGB").tobytes())

    proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", errors="ignore")
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"Vinyl swap ffmpeg failed: {err}")
    print(f"[OK] Rendered precision vinyl swap (#{rank_from:02d} -> #{rank_to:02d}) -> {out_mp4}", flush=True)
