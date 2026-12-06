#!/bin/bash
# [INPUT]: 工作台目录、本机 Python、Homebrew 和系统安装器。
# [OUTPUT]: 显示 Python 检测结果，引导安装和复检。仅首次使用提示补装根证书。
# [POS]: Finder 双击入口。按用户选择安装，官网下载先校验摘要、官方签名和公证。
# [PROTOCOL]: Update this header on change, then check AGENTS.md
cd "$(dirname "$0")" || exit 1
fail() { echo "$1"; read -r -p "按回车退出。" _; exit 1; }
[[ -f app.py && -f workbench.html ]] || fail "请先解压整个工作台文件夹。"
[[ -w . ]] || fail "请把工作台移到可写的文件夹，再双击启动。"
printf '\n每日工作台 · 启动检查\n'
find_python() {
  local p
  problem="这台 Mac 上没找到可用的 Python。"
  for p in "$(command -v python3)" /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
      "$(command -v python3.14)" /opt/homebrew/bin/python3.14 /usr/local/bin/python3.14; do
    [[ -x "$p" ]] || continue
    # 系统占位程序会弹出开发工具安装窗口。
    if [[ "$p" == /usr/bin/python3 ]] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then continue; fi
    if detected=$("$p" -I -c 'import sys
print(sys.version.split()[0])
if sys.version_info < (3,10): sys.exit(10)
import ssl, sqlite3' 2>/dev/null); then
      py="$p"
      return 0
    elif [[ $? == 10 ]]; then
      problem="检测到 Python $detected，版本太旧。"
    elif [[ -n "$detected" ]]; then
      problem="检测到 Python $detected，但无法加载工作台需要的组件。"
    else
      problem="找到了 Python，但它无法运行。"
    fi
  done
  return 1
}
# 将官网下载锁定到已核对的通用安装包。升级时一起核对版本、摘要和签名。
python_version=3.15.2
python_sha=2c6104475535b720b45774c68b0dfc9fcca2235353cf9ff81e05488f89845396
python_site=https://www.python.org/downloads/macos/
pkg=""
find_brew() {
  local candidate
  brew_bin=""
  for candidate in "$(command -v brew)" /opt/homebrew/bin/brew /usr/local/bin/brew; do
    if [[ "$candidate" == /* && -f "$candidate" && -x "$candidate" ]]; then
      brew_bin="$candidate"
      break
    fi
  done
}
install_official() {
  local dir sum signature assessment
  if [[ ! -f "$pkg" ]]; then
    dir=$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/workbench-python.XXXXXX") || {
      echo "无法创建下载文件夹，请检查磁盘空间或选择官网下载。"
      return 1
    }
    pkg="$dir/Python-$python_version.pkg"
    echo "正在从 python.org 下载 Python $python_version（约 82 MB）…"
    if ! /usr/bin/curl -q --proto '=https' --fail --progress-bar --connect-timeout 15 \
        --max-time 600 --retry 2 --max-filesize 100000000 --output "$pkg" \
        "https://www.python.org/ftp/python/$python_version/python-$python_version-macos11.pkg"; then
      pkg=""
      echo "下载未完成。请检查网络后重试，或选择用浏览器下载。"
      return 1
    fi
  fi
  echo "正在检查文件完整性、Python 官方签名和 Apple 公证…"
  sum=$(/usr/bin/shasum -a 256 < "$pkg") || sum=""
  if [[ "${sum%% *}" != "$python_sha" ]]; then
    pkg=""
    echo "下载的文件与官方安装包不一致，已停止。请重新下载。"
    return 1
  fi
  if ! signature=$(LC_ALL=C /usr/sbin/pkgutil --check-signature "$pkg" 2>&1) ||
     [[ "$signature" != *"Developer ID Installer: Python Software Foundation (BMM5U3QVKW)"* ]] ||
     ! assessment=$(LC_ALL=C /usr/sbin/spctl --assess --type install -v "$pkg" 2>&1) ||
     [[ "$assessment" != *"source=Notarized Developer ID"* ]]; then
    echo "无法确认官方签名或 Apple 公证，已停止。请检查网络后重试。"
    return 1
  fi
  echo "检查通过。请在系统安装器里完成安装，点「关闭」后工作台会自动检查。"
  /usr/bin/open -W -n -a /System/Library/CoreServices/Installer.app "$pkg" || {
    echo "打不开系统安装器，请选择用浏览器下载。"
    return 1
  }
}
while ! find_python; do
  find_brew
  printf '\n%s\n工作台需要 Python 3.10 或更高版本才能启动。\n\n' "$problem"
  echo "回车   下载并安装 Python $python_version（推荐）"
  echo "       从官网下载并校验，再由你在系统安装器里确认。"
  [[ -z "$brew_bin" ]] || echo "b      用已安装的 Homebrew 安装 Python 3.14"
  echo "w      打开 Python 官网，自己下载安装包"
  echo "r      已装好，重新检查"
  echo "q      退出"
  echo
  read -r -p "直接按回车，或输入字母后按回车。 " answer || exit 1
  case "$answer" in
    q|Q) exit 0 ;;
    r|R) continue ;;
    "") install_official || continue ;;
    b|B)
      if [[ -z "$brew_bin" ]]; then echo "没找到 Homebrew，请选择其他方式。"; continue; fi
      echo "正在运行 brew install python@3.14，完成后自动检查。"
      "$brew_bin" install python@3.14 || { echo "Homebrew 安装失败。请重试或选择官网下载。"; continue; }
      ;;
    w|W)
      /usr/bin/open "$python_site" || echo "请在浏览器打开 $python_site"
      echo "下载最新正式版的 macOS 安装包（.pkg），双击并按提示安装。"
      read -r -p "装好后回到这里按回车检查，或输入 q 后按回车退出。 " answer || exit 1
      [[ "$answer" == [qQ] ]] && exit 0 ;;
    *) echo "请选择上面列出的选项。"; continue ;;
  esac
  echo "正在重新检查 Python…"
done
echo "Python $detected 检查通过。"
"$py" -I -c 'import socket; s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(("127.0.0.1",8787))' 2>/dev/null ||
  fail "本机端口 8787 不可用。请检查是否已打开工作台。现有程序不会被关闭。"
while "$py" -B -c 'from server.first_run import needs_setup, has_ca; import sys; sys.exit(not (needs_setup() and not has_ca()))'; do
  echo "未检测到 HTTPS 根证书，下载插件等联网功能可能失败。"
  version=$("$py" -I -c 'import sys; print("%s.%s" % sys.version_info[:2])')
  cert="/Applications/Python $version/Install Certificates.command"
  if [[ -f "$cert" ]] && "$py" -I -c 'import sys; sys.exit(not sys.base_prefix.startswith("/Library/Frameworks/Python.framework/"))'; then
    read -r -p "输入 y 运行 Python 自带的证书安装程序，回车跳过。" answer || exit 1
    [[ "$answer" == y ]] || break
    /bin/bash "$cert"
  else
    echo "请检查当前 Python 的证书配置。你仍可使用本地功能。"
    break
  fi
done
echo "运行期间请保留这个窗口。按 Control+C 退出。"
export PATH="$(dirname "$py"):$PATH"
"$py" app.py --open || fail "启动失败。请查看上方提示，检查文件夹权限和端口后再试。"
