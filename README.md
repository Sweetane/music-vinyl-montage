# Music Vinyl Montage

> 面向 AI Coding Agent（Antigravity / Claude Code 等）的**通用音乐推歌、歌单盘点与 MV / 黑胶唱片双模式混剪**端到端制作技能（Skill）。

无论是**日常 1 首单曲推歌**、**3~15 首主题/歌手精选混剪**，还是 **TOP 50 年度歌单纪念大电影**，只需一句话触发本技能，即可自动完成从素材搜集、版本消歧、高清封面核验、无损去水印、Whisper 语音级精准歌词对轴、中外双语翻译、发烧级拟物黑胶唱机渲染，到电影感渐变转场与连续纯黑胶抬针换碟动画的完整制作流程。

---

## 效果预览

### 16:9 横屏模式（全屏 MV / 纯黑胶唱片 / 35mm 动态胶卷片头）

<table>
  <tr>
    <th width="50%" align="center">全屏 MV + 小黑胶 + 右下角双语大字幕</th>
    <th width="50%" align="center">纯黑胶唱片 + 30fps 物理缓动滚动歌词</th>
  </tr>
  <tr>
    <td width="50%" align="center"><img src="./docs/images/demo_mv_landscape.jpg" width="100%" alt="全屏 MV 模式效果预览" /></td>
    <td width="50%" align="center"><img src="./docs/images/demo_vinyl_landscape.jpg" width="100%" alt="横屏纯黑胶模式效果预览" /></td>
  </tr>
  <tr>
    <td width="50%" align="center"><sub>4:3 老 MV 自动模糊衬底不拉伸，左下角写实唱机 + 歌名，右下角大号双语同步歌词</sub></td>
    <td width="50%" align="center"><sub>Technics SL-1200 风格写实唱机 + 极简无横线排版 + 鲜明主次对比滚动歌词</sub></td>
  </tr>
</table>

<p align="center">
  <img src="./docs/images/demo_filmstrip_intro.jpg" width="760" alt="35mm 动态电影胶卷片头" /><br/>
  <sub><b>35mm 动态电影胶卷过场</b>：全专辑封面拼成三轨反向飞掠胶卷，支持经典水平平行与多角度交错重叠两种风格</sub>
</p>

### 9:16 竖屏手机版（小红书 / 抖音 / B 站竖屏原生适配）

<p align="center">
  <img src="./docs/images/demo_vinyl_portrait.jpg" width="320" alt="9:16 竖屏纯黑胶双语滚动歌词" /><br/>
  <sub><b>9:16 竖屏纯黑胶模式</b>：上方 520px 写实大黑胶居中 + 下半屏超大号（58px/36px）水平居中双语滚动歌词</sub>
</p>

---

## 核心特性一览

### 1. 三种视觉形态，全场景自适应
- **模式 A · 全屏 MV / Live 模式（`mv`）**
  - 原生 16:9 铺满；非 16:9（4:3 老 MV 或竖屏）自动用同源高斯模糊暗化底图衬底 + 居中原画，绝不拉伸变形。
  - 左下角放置 **196px 发烧级小黑胶唱机 + 放大歌名 + `歌手名 · 专辑名`**（自动识别 `(feat. ...)` 括号副标缩小字号，长专辑名自动省略或隐藏防重叠）。
  - 右下角与左下角同水平高度放**右对齐大号中外双语同步歌词**（全语言统一微软雅黑粗体，常规原语 `62px` / 译文 `40px`，超长歌名曲目自动切换 `56px / 36px` 留足呼吸空间）。
- **模式 B · 纯黑胶唱片展示模式（`vinyl`）**
  - 无官方 MV 或纯音频曲目专用：高清专辑封面强高斯模糊暗化氛围底图 + 左侧 **500px 发烧级大黑胶唱机** + 极简无横线歌名/歌手/专辑排版 + 右侧 **30fps `ease_out_cubic` 物理缓动五级景深垂直滚动双语歌词**。
  - 鲜明主次对比：当前高亮句放大纯白（横屏 `44px/28px`，竖屏 `58px/36px`），上下辅助句显著缩小变淡（`0.62x`, `alpha=0.38`）。
  - **高亮态预锁定换行 + 智能标点均衡断行**：彻底杜绝缩放过程中 1 行变 2 行的跳行现象。
  - **前后各 2 句真实上下文 + 尾部残句保留**：第 0 秒即呈现完整歌词流消除开头空屏，片段末尾哪怕只唱半句也照常滚动。
- **模式 C · 动态 MV 氛围黑胶模式（`hybrid_vinyl`）**
  - 当找到的 Live 现场或老 MV 画质偏糊、镜头较晃时，用**强高斯模糊暗化的原 MV/Live 作为流动光影背景**，前景叠加纯黑胶唱机与 30fps 滚动双语歌词——既保留现场律动光影，又彻底遮掩画质缺陷。

### 2. 摄影棚级可拆分拟物黑胶唱机 + 零 Token 实时音轨进度追踪
- 内置 `assets/` 三件套高清透明 PNG 写实资产（Technics SL-1200 风格）：
  - `turntable_platter.png`：经典金属频闪圆点铝合金转盘 + 物理微沟槽 + 镜面金属主轴（渲染时自动贴入圆形高清专辑封面并无损叠回中心金属主轴）；
  - `tonearm_base.png`：静止万向轴承底座 + 防滑旋钮 + 刻度配重锤；
  - `tonearm_arm.png`：独立可绕精确万向轴承支点零漂移旋转的镀铬 S 形金属唱臂与斜切铝唱头壳。
- **零 Token 真实物理音轨进度追踪**：
  - 无论纯黑胶、模糊 MV 黑胶还是全屏 MV 模式（横屏/竖屏通吃），均由 FFmpeg 原生 `rotate` 表达式根据片段在整首歌里的真实进度 `[clip_start / song_dur, (clip_start + clip_dur) / song_dur]`，驱动唱臂从最外圈音轨（`+11°`）向内圈尾音区（`+26°`）以真实角速度平滑扫盘，纯本地数学计算，零额外 Token 消耗。

### 3. 16:9 横屏 & 9:16 竖屏手机版双画幅原生支持
- **`16:9` 横屏（`1920×1080`）**：适合 B 站、YouTube、电脑/电视大屏观影。
- **`9:16` 竖屏（`1080×1920`）**：专为小红书、抖音、B 站竖屏设计——纯黑胶模式采用上方居中 520px 大黑胶 + 居中歌名/歌手/专辑 + 下半屏大片严格水平居中的超大号（`58px/36px`）滚动双语歌词；MV 模式采用模糊氛围衬底 + 居中原画 + 下方小黑胶与大号居中双语字幕。

### 4. 三档弹性制作模式 × 两种交互风格
不按曲数一刀切（支持 1 首歌走发烧精剪，也支持多首歌走极速省 Token），开工前由模型智能推荐并交由用户自选或自由混搭：

| 维度 | 极速省 Token 档（Lite） | 平衡标准档（Standard · 默认） | 发烧精剪档（Pro） |
| --- | --- | --- | --- |
| **适用场景** | 随手快剪、省配额、发日常动态 | 常规推歌与中小型歌单 | 重要纪念片、单曲精修、大型 TOP N 盘点 |
| **唱机与双语画质** | 全同款写实唱机与滚动歌词（不缩水） | 同款发烧画质 | 同款发烧画质 |
| **多模态读图抽帧** | 关闭（省 70%+ Token，仅 `ffprobe` 校验） | 首支样片 + 关键水印抽帧 | 全量封面核验 + 水印/硬字幕/断行前后双审 |
| **歌词对轴** | 优先直用带轴 LRC；无轴/Live 跑轻量 `base` | 常规直用 LRC；Live/偏移曲跑 `small` Whisper | 全量片段实测 `small` Whisper 词级精对 |
| **子智能体与胶卷片头** | 不开子智能体、跳过片头片尾 | 按需开启胶卷片头片尾 | 多曲自动多智能体并发 + 35mm 动态胶卷 |

- **交互风格二选一**：
  - **省心版（Hands-off）**：开工前 1 次确认后 AI 全程自动推进并直接合成总片交付（单曲独立片段与原始缓存依然完整保留，方便随时单独改某首）；
  - **操心版（Hands-on）**：在 6 大关键闸门（多版本/同名消歧、缺 MV/低画质 3 选 1、专辑封面核验、原片硬字幕提醒、首支样片与断行复检、全量单曲审阅后再合片）主动停下来请用户把关。

### 5. 语音级精准歌词对轴 & 电影感转场
- **Whisper 语音级精准对轴（`scripts/align_lyrics_whisper.py`）**：直接提取截取后的真实音频片段，用 `faster-whisper (word_timestamps=True)` 识别人声发声时刻，与官方 LRC 做滑窗聚类偏移校验，彻底解决 Live 前奏讲话、间奏删改或无轴纯文本导致的字幕脱节。
- **高级电影感转场（彻底禁用硬线擦除与旋转渐变）**：
  - 轮换**水波纹散开（`circleopen`）、短暂黑场（`fadeblack`）、短暂白场（`fadewhite`）、柔和溶叠（`dissolve`/`fade`）、羽化推进（`smoothleft`）** + `0.75s` 等功率音频交叉淡化（`acrossfade=c1=qsin:c2=qsin`）+ 全片 EBU R128 `-14 LUFS` 响度归一化。
  - **零重影【黑胶抬针换碟动画】（`scripts/vinyl_swap_transition.py`）**：连续两首纯黑胶之间自动织入 2.4 秒真实换碟动画（0° 承接 → 唱臂抬起 26° 且旧碟停转 → 旧碟飞出且背景溶叠 → 新碟飞入落盘 → 唱臂压回 0° 且新碟启转 → 0° 匀速平稳衔接），并压缩接缝叠化至 `0.14s` 彻底杜绝唱针重影。
  - **35mm 动态电影胶卷过场（`scripts/render_filmstrip_cards.py`）**：将全部专辑封面拼成三轨反向飞掠的 35mm 齿孔胶卷（支持经典平行水平与多角度交错重叠两种风格），用于片头、章节卡与片尾。

---

## 目录结构

```text
music-vinyl-montage/
├── SKILL.md                               # Agent 核心技能工作流、首次回复铁律与 6 大确认闸门
├── README.md                              # 项目详细说明文档（含横竖屏成片预览）
├── .gitignore                             # 忽略大体积音视频与临时文件（白名单保留 assets/*.png 与 docs/images/*.jpg）
├── docs/
│   └── images/                            # README 展示例图（MV、横/竖屏纯黑胶、35mm 动态胶卷）
├── assets/                                # 摄影棚级可拆分写实黑胶唱机部件
│   ├── turntable_platter.png              # 1024x1024 经典频闪圆点铝合金转盘 + 黑胶盘面 + 真金属主轴
│   ├── tonearm_base.png                   # 独立静止万向轴承底座 + 防滑旋钮 + 刻度配重锤
│   ├── tonearm_arm.png                    # 独立可旋转镀铬 S 形金属唱臂 + 黑色阳极氧化铝唱头壳
│   └── turntable_meta.json                # 精确标定的旋转轴心、安装点与纸贴/主轴半径参数
├── references/
│   ├── pitfalls-and-tradeoffs.md          # 16 条实战踩坑与审美权衡铁律（歌名/歌词防重叠、防跳行等）
│   └── ui-and-transitions-spec.md         # 拟物唱机、双画幅三形态 UI 与转场技术规范
└── scripts/
    ├── ui_renderer.py                     # 写实唱机装配、实时音轨追踪分件、横竖屏 UI 与专辑名防溢出
    ├── align_lyrics_whisper.py            # faster-whisper 词级时间戳 + LRC 交叉校验对轴引擎
    ├── render_clips_v3.py                 # 三形态单曲渲染器（30fps 滚动双语歌词 + MV 右下角大字幕）
    ├── vinyl_swap_transition.py           # 零重影 2.4s 连续纯黑胶抬针换碟过场动画
    ├── render_filmstrip_cards.py          # 35mm 电影胶卷动态片头、里程碑章节卡与片尾
    └── assemble_final.py                  # 正序/倒序树状分批合片防 OOM + 自动织入换碟动画
```

---

## 环境依赖

- **系统工具**：
  - `ffmpeg` 与 `ffprobe`（需已加入系统 `PATH`）
  - `Node.js`（供 `yt-dlp --js-runtimes node` 解锁 YouTube 高画质）
  - 中文字体：默认使用 Windows 系统自带微软雅黑（`C:\Windows\Fonts\msyhbd.ttc` / `msyh.ttc`）
- **Python 3.10+ 依赖**：
  ```bash
  pip install yt-dlp pillow numpy requests mutagen syncedlyrics faster-whisper rapidfuzz
  ```

---

## 安装与使用

### 1. 安装为 Agent Skill
将本仓库克隆至本地全局 Skills 目录（以 Antigravity 为例）：
```bash
git clone https://github.com/Sweetane/music-vinyl-montage.git ~/.gemini/config/skills/music-vinyl-montage
```

### 2. 对话中直接触发
在新对话中直接描述你的需求，例如：
- **单曲竖屏推歌**：`用 music-vinyl-montage 帮我做一支《歌名 - 歌手》的竖屏纯黑胶推歌视频，剪 20 秒，配双语滚动歌词`
- **多曲精选混剪**：`用 music-vinyl-montage 把这 5 首歌做成 16:9 横屏混剪，有 MV 的放 MV，没 MV 的用纯黑胶，加上转场和片头片尾`
- **年度 TOP N 盘点**：`用 music-vinyl-montage 把我的年度歌单 TOP 20 从低到高倒序剪成一个纪念混剪`

### 3. 命令行独立调用参考
全部核心脚本均已参数化（支持 `--work-dir` 与 `--tmp-dir`，零个人路径硬编码）：

```bash
# 1. Whisper 语音级精准歌词对轴
python scripts/align_lyrics_whisper.py --work-dir . --tmp-dir ./_cache --ranks 1,2,3 --model small

# 2. 单曲渲染（支持 --aspect 16:9|9:16、--fps 24|30|60、--crf 16~20、--watermark、--hide-rank）
python scripts/render_clips_v3.py --work-dir . --tmp-dir ./_cache --aspect 16:9 --fps 30 --crf 19 --workers 3

# 3. 树状分批转场合片（支持 --order asc|desc 正倒序、--no-cards 跳过片头片尾）
python scripts/assemble_final.py --work-dir . --tmp-dir ./_cache --order desc --output ./montage_final.mp4
```

---

## 实战避坑指南

我们在 50 首跨语种（中/英/日/粤/法/意/德/西/辛达林精灵语）年度歌单全流程制作与多轮横竖屏实测中，沉淀了 **16 条高频避坑与审美权衡铁律**，完整收录于 [references/pitfalls-and-tradeoffs.md](references/pitfalls-and-tradeoffs.md)，涵盖：
- 左下角长歌名（含 `feat.` 副标与专辑名）与右下角大号歌词的空间权衡；
- 滚动歌词防缩放跳行、开头零空缺与尾部残句保留；
- 连续黑胶抬针换碟“唱针重影”根因与 `0.14s` 零重影解法；
- 角落水印无损偶数 `crop` 替代 `delogo` 与原片自带硬字幕强提醒；
- YouTube 反机器人风控合规降级、MP4 封装 Opus 假“无声”排查、以及 FFmpeg 超时无 `moov` 假缓存防坑。
