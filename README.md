# Annual MV Montage Skill

将你的年度音乐榜单（QQ 音乐 / 网易云 / Spotify 等 TOP 10 ~ TOP 50）端到端打造成**电影级 1080p 倒序纪念 MV 混剪大电影**的 AI Agent Skill。

## 核心亮点

- **发烧级拟物黑胶唱机（4× 超采样）**：Technics 风格三次贝塞尔 S 形镀铬金属唱臂、多层万向轴承底座、配重锤、防滑旋钮、斜切阳极氧化铝唱头壳（带微缩螺丝、金铜唱头芯与指抬柄）、铝合金转盘托环、物理微沟槽与**静止不随唱片乱转的各向异性蝴蝶结高光**。
- **双模式自适应界面**：
  - **全屏 MV / Live 模式**：左上角极简 `NO.XX/50` + 左下角小黑胶与放大歌名 + 右下角同高度右对齐大号双语歌词（长歌名自动缩 `(feat. ...)` 副标防重叠）。
  - **纯黑胶展示模式**：模糊专辑封面氛围背景 + 左侧 500px 大黑胶唱机 + 右侧 30fps `ease_out_cubic` 物理缓动五级景深滚动双语歌词（高亮态锁定换行防跳行 + 前后两句完整上下文零空屏）。
- **Whisper 语音级精准歌词对轴**：用 `faster-whisper` 直接对真实截取片段音频识别词级时间戳，并与官方 LRC 交叉校验，彻底解决 Live/MV 偏移。
- **电影感转场与 35mm 动态胶卷**：
  - 50 张专辑封面三轨反向飞掠的 35mm 电影齿孔胶卷片头、里程碑章节卡与片尾；
  - 禁用生硬擦除与旋转渐变，采用水波纹散开、短暂黑场、短暂白场、柔和溶叠与羽化推进；
  - 连续纯黑胶之间自动织入 **2.4 秒【抬针 → 停转飞出 → 新碟飞入 → 落针启转】** 专属换碟动画。

## 目录结构

```text
annual-mv-montage/
├── SKILL.md                               # Agent 技能核心工作流规范
├── README.md                              # 项目介绍
├── references/
│   ├── pitfalls-and-tradeoffs.md          # 15 条实战踩坑与审美权衡铁律
│   └── ui-and-transitions-spec.md         # 拟物唱机、双模式 UI 与转场规范
└── scripts/
    ├── ui_renderer.py                     # 4x 超采样发烧黑胶唱机与 UI 生成器
    ├── vinyl_swap_transition.py           # 连续纯黑胶 2.4s 抬针换碟动画
    ├── render_filmstrip_cards.py          # 35mm 动态电影胶卷片头/章节卡/片尾
    ├── align_lyrics_whisper.py            # faster-whisper 语音级歌词对轴
    ├── render_clips_v3.py                 # 双模式单曲渲染 + 30fps 滚动歌词引擎
    └── assemble_final.py                  # 倒序树状合片与电影感转场合成
```

## 依赖环境

- Python 3.10+：`yt-dlp`、`pillow`、`numpy`、`requests`、`mutagen`、`syncedlyrics`、`faster-whisper`、`rapidfuzz`
- 系统工具：`ffmpeg` / `ffprobe`、Node.js（`yt-dlp` YouTube JS runtime）

## 安装到 Antigravity / Claude Code

将本目录克隆至本地全局 Skills 目录（例如 `~/.gemini/config/skills/annual-mv-montage`），对话中提出“把我的年度歌单做成 MV 混剪”即可自动触发本技能。
