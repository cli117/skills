# Skills

我在不同电脑之间共用的 Agent Skills。每个技能都放在独立目录里，可以单独安装。

## 技能目录

| 技能 | 用途 | 运行环境 |
| --- | --- | --- |
| [mp3-to-leadsheet](skills/mp3-to-leadsheet/SKILL.md) | 从本地音频制作钢琴弹唱谱，导出原调与降全音 PDF、MusicXML、和弦手型谱和离线跟唱播放器 | [macOS / Linux，支持纯 CPU](skills/mp3-to-leadsheet/references/runtime.md) |

## 在 Codex 中安装

把这句话发给 Codex 即可安装单个技能。

```text
请用 $skill-installer 安装 https://github.com/cli117/skills/tree/main/skills/mp3-to-leadsheet
```

安装后，在下一轮对话中附上你有权使用的音频，或提供本地文件路径。

```text
$mp3-to-leadsheet 请把这份录音做成钢琴弹唱谱和跟唱播放器。
```

首次使用会先检查本机环境，按需安装依赖和缓存模型。安装系统软件可能需要管理员权限。音频在本地处理。

## 从另一台电脑添加技能

1. 首次使用时执行 `git clone https://github.com/cli117/skills.git`。已有本地仓库时先在仓库中执行 `git pull --ff-only`。
2. 将完整的技能目录放到 `skills/<技能名>/`，确保入口是 `SKILL.md`，并保留所需脚本、资源及参考文件。
3. 在上方目录表添加一行。提交前用 `git diff --cached` 核对将公开的内容，避免提交密钥、个人配置、用户素材和运行缓存。
