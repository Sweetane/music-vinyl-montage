import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from vinyl_swap_transition import make_vinyl_swap_video

# 严格禁用任何硬线 wipe 擦除与 radial 旋转渐变！
# 采用高级电影感转场：水波纹散开(circleopen)、短暂黑场(fadeblack)、短暂白场(fadewhite)、柔和溶叠(dissolve/fade)、柔和羽化渐变推进(smoothleft)
MV_TO_MV_TRANS = ["dissolve", "fadeblack", "circleopen", "fade", "smoothleft", "fadewhite"]
MV_TO_VINYL_TRANS = ["circleopen", "fadeblack", "dissolve", "fadewhite", "smoothleft"]
VINYL_TO_ANY_TRANS = ["dissolve", "circleopen", "fadeblack", "smoothleft", "fade"]


def probe_duration(path: Path) -> float:
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    return float((res.stdout or "0").strip() or 0)


def pick_transition(kind_a: str, kind_b: str, idx: int) -> str:
    if kind_a == "swap" or kind_b == "swap":
        # 换碟动画首尾直接以极柔短溶叠衔接两张黑胶，浑然一体！
        return "dissolve"
    if kind_a == "card" or kind_b == "card":
        return "fadeblack" if idx % 2 == 0 else "dissolve"
    if kind_a == "mv" and kind_b == "mv":
        return MV_TO_MV_TRANS[idx % len(MV_TO_MV_TRANS)]
    if kind_a == "mv" and kind_b == "vinyl":
        return MV_TO_VINYL_TRANS[idx % len(MV_TO_VINYL_TRANS)]
    return VINYL_TO_ANY_TRANS[idx % len(VINYL_TO_ANY_TRANS)]


def xfade_chain(items: list[tuple[Path, str]], out_path: Path, video_trans_dur: float = 0.85, audio_fade_dur: float = 0.70, offset_idx: int = 0, preset: str = "veryfast"):
    """
    将一组 (path, kind) 视频用生动渐变 xfade + 短促平滑 acrossfade 串联。
    注意：video_trans_dur 与 audio_fade_dur 保持一致对齐，保证音画同步无偏移；
    使用较短的 0.75s 交叉淡化，让每首歌切换干脆利落又丝滑。
    """
    if len(items) == 1:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(items[0][0]), "-c", "copy", str(out_path)], check=True)
        return

    paths = [p for p, _ in items]
    kinds = [k for _, k in items]
    durs = [probe_duration(p) for p in paths]

    cmd = ["ffmpeg", "-y", "-v", "error"]
    for p in paths:
        cmd += ["-i", str(p)]

    vf_parts = []
    af_parts = []
    for i in range(len(paths)):
        vf_parts.append(f"[{i}:v]settb=AVTB,fps=30,format=yuv420p[v{i}]")
        af_parts.append(f"[{i}:a]asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo[a{i}]")

    cur_v = "v0"
    cur_a = "a0"
    cum_dur = durs[0]

    for i in range(1, len(paths)):
        t_name = pick_transition(kinds[i - 1], kinds[i], offset_idx + i)
        # 关键防重影：swap 换碟过场首尾已保持 0° 压盘平稳态，转场窗口压缩至 0.14s 极短柔接，彻底杜绝两根唱针重叠重影！
        if kinds[i - 1] == "swap" or kinds[i] == "swap":
            d = 0.14
        else:
            d = min(video_trans_dur, durs[i - 1] * 0.30, durs[i] * 0.30)
        off = max(0.1, cum_dur - d)
        next_v = f"xv{i}" if i < len(paths) - 1 else "vout"
        next_a = f"xa{i}" if i < len(paths) - 1 else "aout"
        vf_parts.append(f"[{cur_v}][v{i}]xfade=transition={t_name}:duration={d:.3f}:offset={off:.3f}[{next_v}]")
        af_parts.append(f"[{cur_a}][a{i}]acrossfade=d={d:.3f}:c1=qsin:c2=qsin[{next_a}]")
        cur_v = next_v
        cur_a = next_a
        cum_dur = cum_dur + durs[i] - d

    fc = ";".join(vf_parts + af_parts)
    cmd += [
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", preset, "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(out_path),
    ]
    subprocess.run(cmd, check=True)


def main():
    parser = argparse.ArgumentParser(description="通用多曲电影感转场与黑胶抬针换碟合片器")
    parser.add_argument("--work-dir", type=str, default=".", help="工程目录（含 songs_catalog.json）")
    parser.add_argument("--tmp-dir", type=str, default="", help="中间缓存目录（默认 <work-dir>/_cache）")
    parser.add_argument("--output", type=str, default="", help="输出成片路径（默认 <work-dir>/montage_final.mp4）")
    parser.add_argument("--order", type=str, choices=["asc", "desc"], default="asc", help="播放顺序：asc 正序（1->N）/ desc 倒序（N->1）")
    parser.add_argument("--no-cards", action="store_true", help="跳过片头/章节卡/片尾，仅直接衔接歌曲片段")
    args = parser.parse_args()

    work_dir = Path(args.work_dir).resolve()
    tmp_root = Path(args.tmp_dir).resolve() if args.tmp_dir else (work_dir / "_cache")
    catalog_path = work_dir / "songs_catalog.json"
    clips_dir = tmp_root / "clips"
    cards_dir = tmp_root / "cards"
    parts_dir = tmp_root / "parts"
    ui_dir = tmp_root / "ui_cache"
    final_out = Path(args.output).resolve() if args.output else (work_dir / "montage_final.mp4")

    parts_dir.mkdir(parents=True, exist_ok=True)
    cards_dir.mkdir(parents=True, exist_ok=True)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    mode_by_rank = {s["rank"]: (s.get("render_mode") or "mv") for s in catalog}
    ranks = sorted(mode_by_rank.keys(), reverse=(args.order == "desc"))

    timeline: list[tuple[Path, str]] = []
    if not args.no_cards and (cards_dir / "intro.mp4").exists():
        timeline.append((cards_dir / "intro.mp4", "card"))

    prev_song_rk = None
    prev_song_mode = None
    for rk in ranks:
        inserted_card = False
        if not args.no_cards and args.order == "desc":
            for milestone, key in [(20, "top20"), (10, "top10"), (3, "top3"), (1, "no1")]:
                if rk == milestone and (cards_dir / f"{key}.mp4").exists():
                    timeline.append((cards_dir / f"{key}.mp4", "card"))
                    inserted_card = True

        cur_mode = mode_by_rank.get(rk, "mv")
        if (not inserted_card) and prev_song_mode == "vinyl" and cur_mode == "vinyl" and prev_song_rk is not None:
            swap_mp4 = cards_dir / f"vinyl_swap_{prev_song_rk:02d}_to_{rk:02d}.mp4"
            make_vinyl_swap_video(prev_song_rk, rk, swap_mp4, duration=2.4, ui_dir=ui_dir)
            timeline.append((swap_mp4, "swap"))

        clip = clips_dir / f"clip_{rk:02d}.mp4"
        if clip.exists() and clip.stat().st_size > 100_000:
            timeline.append((clip, cur_mode))
            prev_song_rk = rk
            prev_song_mode = cur_mode
        else:
            raise FileNotFoundError(f"Missing clip: {clip}")

    if not args.no_cards and (cards_dir / "outro.mp4").exists():
        timeline.append((cards_dir / "outro.mp4", "card"))

    print(f"Total timeline segments: {len(timeline)}", flush=True)

    batch_size = 10
    part_items: list[tuple[Path, str]] = []
    for idx in range(0, len(timeline), batch_size):
        chunk = timeline[idx : idx + batch_size]
        p_out = parts_dir / f"part_{len(part_items)+1:02d}.mp4"
        print(f"Fusing batch {len(part_items)+1} ({len(chunk)} segments) -> {p_out.name} ...", flush=True)
        xfade_chain(chunk, p_out, video_trans_dur=0.75, offset_idx=idx, preset="fast")
        part_items.append((p_out, chunk[-1][1]))

    print(f"Fusing {len(part_items)} parts into final output -> {final_out} ...", flush=True)
    xfade_chain(part_items, final_out, video_trans_dur=0.75, offset_idx=3, preset="veryfast")
    final_dur = probe_duration(final_out)
    size_mb = final_out.stat().st_size / (1024 * 1024)
    print(f"\nALL DONE! {final_out}")
    print(f"Duration: {int(final_dur//60)}m {int(final_dur%60)}s | Size: {size_mb:.1f} MB", flush=True)


if __name__ == "__main__":
    main()
