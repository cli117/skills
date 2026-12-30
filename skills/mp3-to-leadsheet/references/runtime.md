# macOS 与 Linux 运行环境

## 首次使用

把完整的 `mp3-to-leadsheet` 目录放到目标机器的技能目录。若拿到的是单个技能的 tar.gz 压缩包，在压缩包所在目录执行以下命令。

```bash
skills="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skills"
tar -xzf mp3-to-leadsheet.tar.gz -C "$skills"
```

运行时使用技能的实际路径。以下示例按默认位置定位，所有命令都以之后处理音频的账号运行。

```bash
K="${CODEX_HOME:-$HOME/.codex}/skills/mp3-to-leadsheet"
S="$K/scripts/score"
bash "$S" doctor || bash "$S" setup --install-system
```

- `doctor` 离线检查原生工具、Python 包和指定模型，成功后直接开始制作。
- `setup` 准备用户目录中的工具、Python 3.11 虚拟环境、[依赖](requirements.txt)和模型。已有可用环境可以直接加载模型。
- `setup --install-system` 还会补齐缺少的系统包。脚本完成后会实际导入依赖并加载模型。系统包管理器需要安装权限，整个技能应由普通工作账号运行。
- 默认模型为 `adefossez/HTDemucs`。精细分轨使用 `bash "$S" doctor htdemucs_ft || bash "$S" setup --install-system htdemucs_ft`，对应 `adefossez/HTDemucs-ft`。

## 系统依赖与排查

两端都需要 Bash、带 libmp3lame 的 FFmpeg（含 ffprobe）和 LilyPond 2.24 或更新版本。安装 Python 包时优先复用可用的 [uv](https://docs.astral.sh/uv/getting-started/installation/)，缺少时通过 Python 3 的 venv 和 pip 在运行目录引导安装。Linux 使用 [PyTorch CPU 包](https://docs.astral.sh/uv/reference/cli/#uv-pip-install--torch-backend)，无需 GPU、CUDA、声卡或桌面环境。

**Ubuntu 24.04 / Debian 12** 使用 apt。普通账号通过 `sudo -n` 仅执行 apt 操作。若账号没有权限，把自检列出的缺项交给管理员安装，再用工作账号继续。完整依赖的手动安装命令如下，已有 uv 时可以省略 `python3-venv`。

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends ffmpeg lilypond ghostscript fontconfig fonts-noto-cjk libfluidsynth3 python3-venv
```

其他 Linux 发行版用本机包管理器安装对应工具、Noto Sans CJK SC 字体与 FluidSynth 动态库。钢琴默认使用 pretty_midi 自带的 TimGM6mb 音库，可用 `LEADSHEET_SOUNDFONT` 指向本地 GM 格式的 SF2 文件。

**macOS（Apple Silicon）** 使用系统 CoreAudio 音库 `gs_instruments.dls`、冬青黑体简体中文和 Avenir Next。分轨使用 CPU，音高分析可使用 MPS。若缺少 Swift 工具链，运行 `xcode-select --install` 并在系统界面完成安装。缺少 FFmpeg 或 LilyPond 时可用 [Homebrew](https://brew.sh/) 安装，手动命令为 `brew install ffmpeg lilypond`。没有 Homebrew 时也可提前把所需工具放到 PATH。

## 缓存与迁移

- 默认运行根目录为 `~/.local/share/mp3-to-leadsheet`，可统一设置 `LEADSHEET_RUNTIME`。私有 uv 位于 `tools/bin`，Python 位于 `venv/bin`。LilyPond 依次查找 `LILYPOND` 指定的程序、运行根目录下的 `lilypond/bin/lilypond` 和系统 PATH。
- 首次安装会访问系统软件源、Python 发行源、PyPI、PyTorch CPU 索引（Linux）和 Hugging Face 中实际缺少的资源。日常命令离线加载模型，用户音频保留在本地。
- 离线机器可预置目标平台对应的系统包、Python、uv 和 Python 包缓存，复制完整的 Hugging Face 缓存并保留内部软链接。用 `HF_HOME` 指定缓存根目录，通过 `UV_OFFLINE=1 HF_HUB_OFFLINE=1 bash "$S" setup` 验证。跨系统迁移时在目标平台重新创建虚拟环境。
