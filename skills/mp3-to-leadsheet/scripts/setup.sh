#!/bin/bash
# Invoked by score with the resolved runtime and the original subcommand.
set -euo pipefail
runtime="$1"
mode="$2"
shift 2
python="$runtime/venv/bin/python"
export PATH="$runtime/tools/bin:$PATH"
requirements="$(dirname "$0")/../references/requirements.txt"
install_system=false
if [[ "$mode" == setup && "${1:-}" == --install-system ]]; then
    install_system=true
    shift
fi
model="${1:-htdemucs}"
if [[ $# -gt 1 || ( "$model" != htdemucs && "$model" != htdemucs_ft ) ]]; then
    echo 'score doctor [htdemucs|htdemucs_ft] | score setup [--install-system] [htdemucs|htdemucs_ft]' >&2
    exit 2
fi

fail() { echo "$*" >&2; exit 1; }

check_system() {
    missing=()
    if ! ffprobe -version >/dev/null 2>&1 || ! ffmpeg -hide_banner -encoders 2>/dev/null | grep -w libmp3lame >/dev/null; then
        missing+=(ffmpeg)
    fi
    local version
    version=$("${LILYPOND:-lilypond}" --version 2>/dev/null | awk 'NR==1 {print $3}' || true)
    if [[ ! "$version" =~ ^([0-9]+)\.([0-9]+) ]] ||
       (( BASH_REMATCH[1] < 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] < 24) )); then
        [[ -z "${LILYPOND:-}" ]] || fail "请检查 LILYPOND，需要 LilyPond 2.24+：$LILYPOND"
        missing+=(lilypond)
    fi
    case "$OSTYPE" in
        linux*)
            command -v gs >/dev/null || missing+=(ghostscript)
            command -v fc-match >/dev/null || missing+=(fontconfig)
            if ! fc-match -f '%{family}' 'Noto Sans CJK SC' 2>/dev/null | grep -F 'Noto Sans CJK SC' >/dev/null; then
                missing+=(fonts-noto-cjk)
            fi
            if ! /sbin/ldconfig -p 2>/dev/null | grep -F 'libfluidsynth.so.' >/dev/null; then
                missing+=(libfluidsynth3)
            fi
            if [[ -n "${LEADSHEET_SOUNDFONT:-}" && ! -r "$LEADSHEET_SOUNDFONT" ]]; then
                fail "无法读取 LEADSHEET_SOUNDFONT：$LEADSHEET_SOUNDFONT"
            fi
            if [[ ! -x "$python" ]] && ! command -v uv >/dev/null && ! python3 -c 'import ensurepip, venv' 2>/dev/null; then
                missing+=(python3-venv)
            fi
            ;;
        darwin*)
            xcrun --find swiftc >/dev/null 2>&1 || fail '缺少 Swift 编译器，请运行 xcode-select --install 完成系统安装。'
            [[ -r /System/Library/Components/CoreAudio.component/Contents/Resources/gs_instruments.dls ]] ||
                fail '请检查 macOS CoreAudio 音库 gs_instruments.dls。'
            ;;
        *) fail "不支持当前系统 $OSTYPE" ;;
    esac
}

install_packages() {
    echo "待安装的系统包：$*" >&2
    "$install_system" || fail "可执行 score setup --install-system $model 补齐依赖。"
    if [[ "$OSTYPE" == darwin* ]]; then
        command -v brew >/dev/null || fail '需要 Homebrew 或手动安装上列依赖，详见 references/runtime.md。'
        brew install "$@"
    else
        command -v apt-get >/dev/null || fail '请用当前发行版的包管理器安装对应依赖，详见 references/runtime.md。'
        local apt=(apt-get)
        if (( EUID != 0 )); then
            command -v sudo >/dev/null || fail '安装上列系统包需要管理员权限。'
            apt=(sudo -n apt-get)
        fi
        "${apt[@]}" update
        "${apt[@]}" install -y --no-install-recommends "$@"
    fi
}

check_runtime() {
    [[ -x "$python" ]] || { echo "缺少 Python 运行环境：$python" >&2; return 3; }
    "$python" - "$model" <<'PY'
import sys
try:
    import torch, torchcrepe, pymupdf, scipy, soundfile, PIL
    from demucs.hf import get_hf_model
    if sys.platform == 'linux':
        import fluidsynth, pretty_midi
except (ImportError, OSError) as exc:
    print(f'运行依赖不可用：{exc}', file=sys.stderr)
    sys.exit(3)
try:
    sources = get_hf_model(sys.argv[1]).sources
except OSError as exc:
    raise SystemExit(f'模型 {sys.argv[1]} 加载失败：{exc}')
print('PyTorch', torch.__version__, sys.argv[1], sources)
PY
}

check_system
if (( ${#missing[@]} )); then
    install_packages "${missing[@]}"
    check_system
    (( ${#missing[@]} == 0 )) || fail "请检查系统版本和 PATH，仍缺少：${missing[*]}"
fi
if [[ "$mode" == doctor ]]; then
    export HF_HUB_OFFLINE=1
    check_runtime
    exit
fi

# Only missing Python packages require uv. An existing environment can fetch a model directly.
check_runtime && exit 0
rc=$?
(( rc == 3 )) || exit "$rc"
if ! command -v uv >/dev/null; then
    if ! python3 -c 'import ensurepip, venv' 2>/dev/null; then
        if [[ "$OSTYPE" == darwin* ]]; then
            install_packages uv
        else
            install_packages python3-venv
        fi
    fi
    if ! command -v uv >/dev/null; then
        python3 -m venv "$runtime/tools"
        "$runtime/tools/bin/python" -m pip install --disable-pip-version-check uv==0.12.19
    fi
fi
if [[ ! -x "$python" ]]; then
    uv venv --python 3.11 "$runtime/venv"
fi
packages=(-r "$requirements")
if [[ "$OSTYPE" == linux* ]]; then
    packages+=(--torch-backend cpu)
fi
uv pip install --python "$python" "${packages[@]}"
check_runtime
