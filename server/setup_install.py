"""
[INPUT]: 本机工具、随包 npm 锁文件、指定版本和校验值的 Mac 下载包。
[OUTPUT]: 补装采集环境、按用户授权登录，为验证和采集临时启动小红书服务。
[POS]: 只接受固定下载来源和小红书扫码授权，不接受来自页面的命令、下载地址或路径。
[PROTOCOL]: Update this header on change, then check AGENTS.md
"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import socket
import subprocess
import tempfile
import threading
import time

from scripts.sync.social.common import tool_binary, tools_root

NODE = "24.18.0"
NODE_HASH = {
    "arm64": "e1a97e14c99c803e96c7339403282ea05a499c32f8d83defe9ef5ec66f979ed1",
    "x64": "dfd0dbd3e721503434df7b7205e719f61b3a3a31b2bcf9729b8b91fea240f080",
}
XHS = "v2.8.0"
XHS_HASH = {
    "login": "8cc3bd0f6368d63b668ab93c6700421f72ec859db11611f80b10a57ba3bdaf81",
    "mcp": "0153025d0c3b05d51e93f8d281fd05bbcc4c63727a9ff54f174c2449b674384b",
}
lock = threading.Lock()


def xhs_home():
    return tools_root() / "xiaohongshu"


def cookies():
    return xhs_home() / "cookies.json"


def has_login():
    try:
        session = json.loads(cookies().read_text())
        return bool(session.get("cookies") if isinstance(session, dict) else session)
    except (OSError, ValueError):
        return False


def managed_service(config):
    if config.exists():
        try:
            if "xiaohongshu" in json.loads(config.read_text()).get("mcpServers", {}):
                return False
        except (ValueError, TypeError, AttributeError):
            return False
    return (xhs_home() / "mcp").is_file()


def environment(**extra):
    # 外部安装包与登录工具不继承工作台密钥或其他业务配置。
    allowed = {"HOME","PATH","TEMP","TMPDIR","USER","LANG","HTTPS_PROXY","HTTP_PROXY","NO_PROXY","ALL_PROXY","XHS_PROXY"}
    return {**{k:v for k,v in os.environ.items() if k.upper() in allowed}, **extra}


def run(args, folder, error, timeout=180, **extra):
    env = environment(**extra)
    env["PATH"] = str(Path(args[0]).parent) + os.pathsep + env.get("PATH", "")
    try:
        subprocess.run(args, cwd=folder, check=True, timeout=timeout, env=env, umask=0o077,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(error) from exc


def download(url, target, digest):
    run(["/usr/bin/curl", "-q", "--proto", "=https", "--proto-redir", "=https", "-fsSL",
         "--max-time", "165", "--max-filesize", "200000000", "-o", target, url], target.parent,
        "下载 " + url.split("/")[2] + " 的安装包失败。请检查网络或代理后重试。")
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise ValueError("安装包校验失败，已停止。请检查网络后重试。")


def runtime(stage, arch):
    name = f"node-v{NODE}-darwin-{arch}"
    dest = tools_root() / name
    if not dest.exists():
        archive = stage / "node.tar.gz"
        download(f"https://nodejs.org/dist/v{NODE}/{name}.tar.gz", archive, NODE_HASH[arch])
        run(["/usr/bin/tar", "-xzf", archive], stage, "无法解压 Node.js，请检查磁盘空间。")
        (stage / name).rename(dest)
    return dest / "bin" / "node"


def install_cli(tool, stage, arch, node):
    node = node or runtime(stage, arch)
    folder = stage / tool
    folder.mkdir()
    raw = Path(__file__).with_name(tool + ".lock.json").read_text()
    (folder / "package-lock.json").write_text(raw)
    (folder / "package.json").write_text(json.dumps(json.loads(raw)["packages"][""]))
    run([node.parent / "npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund",
         "--global=false", "--prefix", folder, "--registry=https://registry.npmjs.org",
         "--cache", stage / "cache", "--fetch-retries=1"], folder,
        f"{tool} 安装失败。请检查 npm 网络和磁盘空间后重试。")
    bindir = folder / "node_modules" / ".bin"
    (bindir / "node").symlink_to(node)
    run([bindir / tool, "--version"], folder, tool+" 无法启动，请检查 Node.js 或使用手动设置。", 15)
    folder.rename(tools_root() / tool)


def prepare(key, info):
    needs_service = key == "xhs" and not info["configured"]
    if info["installed"] and not needs_service:
        return
    arch = {"arm64":"arm64", "x86_64":"x64"}.get(platform.machine())
    if platform.system() != "Darwin" or not arch or needs_service and arch != "arm64":
        raise ValueError("自动安装支持 Mac，小红书新服务需要 Apple 芯片。请使用手动设置。")
    root = tools_root()
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)
        if not info["installed"]:
            node = Path(tool_binary("node")) if info["node"] >= 24 else None
            if node and not (node.parent / "npm").is_file():
                node = None
            install_cli("xreach" if key == "x" else "mcporter", stage, arch, node)
        if needs_service:
            folder = stage / "xiaohongshu"
            folder.mkdir(mode=0o700)
            for name, digest in XHS_HASH.items():
                target = folder / name
                download(f"https://github.com/xpzouying/xiaohongshu-mcp/releases/download/{XHS}/xiaohongshu-{name}-darwin-arm64", target, digest)
                target.chmod(0o700)
            folder.rename(xhs_home())


def authorize(key, info, consent):
    if os.environ.get("WB_SETUP_TRIAL"):
        raise ValueError("隔离预览不读取账号。请在本机试用包中完成登录和验证。")
    if key == "xhs" and consent == "scan" and info.get("service"):
        run([xhs_home() / "login"], xhs_home(), "扫码未完成。请检查网络，重新打开扫码窗口。",
            360, COOKIES_PATH=str(cookies()))
    else:
        raise ValueError("登录状态已变化，请重新检测。")


@contextmanager
def connection(config):
    if not managed_service(config) or not has_login():
        yield config
        return
    # 只在读取期间监听随机本机端口。访问令牌不写入用户的 mcporter 设置。
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    addr = f"127.0.0.1:{port}"
    token = secrets.token_urlsafe(32)
    env = environment(AUTH_TOKEN=token, COOKIES_PATH=str(cookies()))
    with tempfile.TemporaryDirectory(dir=xhs_home()) as tmp:
        path = Path(tmp) / "mcporter.json"
        path.write_text(json.dumps({"mcpServers":{"xiaohongshu":{
            "baseUrl":"http://"+addr+"/mcp", "headers":{"Authorization":"Bearer "+token}}}}))
        proc = subprocess.Popen([xhs_home() / "mcp", "-port="+addr], cwd=xhs_home(), env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, umask=0o077)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise ValueError("小红书服务未启动，请重新扫码或检查安装。")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=.2):
                        break
                except OSError:
                    time.sleep(.15)
            else:
                raise ValueError("小红书服务启动超时，请重试。")
            yield path
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
