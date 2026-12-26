# Music Vinyl Montage Skill

通用的**音乐推歌、歌单盘点与 MV / 黑胶唱片双模式混剪** AI Agent Skill。无论是单曲安利、主题歌单、歌手精选，还是 TOP N 排行榜/年度歌单大电影，都能一键套用本技能的拟物黑胶美学与工程流水线。

## 双模式视觉体系

1. **有 MV 模式（全屏 MV / Live）**：
   - 全屏自适应画面（非 16:9 自动同源模糊铺底不拉伸，平台角落水印优先无损偶数 `crop`）；
   - 左下角 4× 超采样发烧级拟物小黑胶唱机 + 放大歌名/歌手（`(feat. ...)` 副标自动缩字号防重叠）；
   - 右下角同水平高度右对齐大号中外双语同步歌词（全语言统一微软雅黑粗体）。
2. **无 MV 模式（纯黑胶唱片展示）**：
   - 高清专辑封面高斯模糊氛围底图 + 左侧 500px 发烧级大黑胶唱机（S 形镀铬金属唱臂、万向轴承底座、配重锤、斜切铝唱头壳与指抬柄、**静止各向异性蝴蝶结高光**）；
   - 右侧 30fps `ease_out_cubic` 物理缓动五级景深滚动双语歌词（高亮态锁定换行防跳行 + 前后两句上下文零空屏 + 末尾残句不遗漏）。

## 核心特性

- **Whisper 语音级精准歌词对轴**：直接对真实截取片段音频做词级时间戳对齐，彻底告别 Live/MV 轴偏。
- **电影感转场 & 抬针换碟动画**：水波纹散开、短暂黑场、短暂白场、柔和溶叠、羽化推进 + 连续纯黑胶 2.4 秒【抬针 → 停转飞出 → 新碟飞入 → 落针启转】过场。
- **35mm 动态胶卷过场**：可选将歌单专辑封面拼成三轨反向飞掠的 35mm 齿孔胶卷片头、章节卡与片尾。
- **沉淀 15 条实战避坑与权衡铁律**：详见 `references/pitfalls-and-tradeoffs.md`。

## 目录结构

```text
music-vinyl-montage/
├── SKILL.md                               # 通用推歌与混剪技能规范
├── README.md                              # 项目说明
├── references/
│   ├── pitfalls-and-tradeoffs.md          # 15 条实战踩坑与审美权衡铁律
│   └── ui-and-transitions-spec.md         # 拟物唱机、双模式 UI 与转场规范
└── scripts/
    ├── ui_renderer.py                     # 4x 超采样发烧黑胶唱机与 UI 生成器
    ├── vinyl_swap_transition.py           # 连续纯黑胶 2.4s 抬针换碟动画
    ├── render_filmstrip_cards.py          # 35mm 动态电影胶卷片头/章节卡/片尾
    ├── align_lyrics_whisper.py            # faster-whisper 语音级歌词对轴
    ├── render_clips_v3.py                 # 双模式单曲渲染 + 30fps 滚动歌词引擎
    └── assemble_final.py                  # 倒序/正序树状合片与电影感转场合成
```
