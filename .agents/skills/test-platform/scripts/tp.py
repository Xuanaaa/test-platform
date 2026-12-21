"""TestHub CLI. Never log request bodies, variable values, or authentication material."""

import argparse
import hmac
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from dotenv.parser import parse_stream
from jwcrypto import jwe, jwk
from jwcrypto.common import JWException

BINDING = Path(".test-platform.json")
RESERVED = {"TP_TOKEN", "TP_TOKEN_FILE", "TP_PROJECT_ID", "TP_PROJECT_KEY"}
KEY = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]{0,127}")


class Failure(Exception):
    pass


def endpoint(url: str) -> str:
    parsed = urlsplit(url)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (parsed.scheme != "https" and not (local and parsed.scheme == "http"))
    ):
        raise Failure("需要可信的 HTTPS 地址，仅回环地址允许 HTTP")
    return url.rstrip("/")


def token():
    filename = os.getenv("TP_TOKEN_FILE")
    return Path(filename).read_text().strip() if filename else os.getenv("TP_TOKEN", "")


class Client:
    def __init__(self, url: str, bearer: str, transport=None):
        self.http = transport or httpx.Client(base_url=endpoint(url), timeout=20, follow_redirects=False)
        self.bearer = bearer
        self.public_key = None

    @staticmethod
    def check(response):
        if response.status_code != 200:
            try:
                detail = response.json()["detail"]
            except (ValueError, TypeError, KeyError):
                detail = None
            raise Failure(
                f"HTTP {response.status_code}  " + (detail if isinstance(detail, str) else "请求失败")
            )
        return response.json()

    def lookup(self, key: str):
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", key):
            raise Failure("项目标识不合法")
        info = self.check(self.http.get("/api/v1/projects/by-key/" + quote(key, safe="")))
        return {"project_id": info["id"], "project_key": info["project_key"]}

    def call(self, route: str, data: dict) -> dict:
        if not self.bearer:
            raise Failure("请通过 TP_TOKEN_FILE 或 TP_TOKEN 提供令牌")
        if self.public_key is None:
            self.public_key = jwk.JWK(**self.check(self.http.get("/api/v1/config/public-key")))
        reply_key = jwk.JWK.generate(kty="oct", size=256)
        path = "/api/v1/config/" + route
        obj = {"path": path, "data": data, "reply_key": reply_key.get("k")}
        msg = jwe.JWE(
            json.dumps(obj, ensure_ascii=False).encode(),
            protected={"alg": "RSA-OAEP-256", "enc": "A256GCM"},
            recipient=self.public_key,
        )
        response = self.http.post(
            path,
            json={"sealed": msg.serialize(compact=True)},
            headers={"Authorization": "Bearer " + self.bearer},
        )
        result = jwe.JWE(algs=["dir", "A256GCM"])
        result.deserialize(self.check(response)["sealed"], key=reply_key)
        return json.loads(result.payload)


def read_dotenv(path: Path):
    if path.is_symlink():
        raise Failure("拒绝读写符号链接")
    text = path.read_bytes().decode("utf-8") if path.exists() else ""
    rows = list(parse_stream(io.StringIO(text)))
    values = {}
    for row in rows:
        if row.error or (
            row.key is not None and (row.value is None or not KEY.fullmatch(row.key) or row.key in values)
        ):
            raise Failure(f".env 第 {row.original.line} 行格式无效或键名重复")
        if row.key is not None:
            values[row.key] = row.value
    return text, rows, values


def write_private(path: Path, content: str, previous: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content.encode("utf-8"))
        if path.is_symlink() or (path.read_bytes().decode("utf-8") if path.exists() else "") != previous:
            raise Failure("本地文件已变更，停止覆盖")
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def update_dotenv(path, original, rows, updates):
    def encode(key):
        value = updates.pop(key).replace("\\", "\\\\").replace("'", "\\'")
        return f"{key}='{value}'"

    parts = []
    newline = "\r\n" if "\r\n" in original else "\n"
    for row in rows:
        raw = row.original.string
        if row.key in updates:
            prefix = re.match(r"\s*(?:export\s+)?", raw).group()
            raw = prefix + encode(row.key) + newline
        parts.append(raw)
    content = "".join(parts)
    if updates and content and not content.endswith(("\n", "\r")):
        content += newline
    for key in sorted(updates):
        content += encode(key) + newline
    write_private(path, content, original)


def sync_history(client, prefix, env, path):
    # Changing the token, environment, project or server deliberately resets the baseline.
    context = ["test-platform dotenv v1", str(client.http.base_url), prefix, env]

    def fingerprint(key, value):
        content = json.dumps([*context, key, value], ensure_ascii=False).encode()
        return hmac.digest(client.bearer.encode(), content, "sha256").hex()

    if path.is_symlink():
        raise Failure("同步状态文件不能是符号链接")
    original = path.read_text() if path.exists() else ""
    previous = json.loads(original) if original else {}
    context_id = fingerprint("", "")
    if not isinstance(previous, dict):
        raise Failure("本地同步状态格式无效")
    baseline = previous.get("matches", {}) if previous.get("context") == context_id else {}
    if not isinstance(baseline, dict):
        raise Failure("本地同步状态格式无效")
    return original, context_id, baseline, fingerprint


def synchronize(client, prefix, args):
    path = args.file
    if args.command == "push" and not path.is_file():
        raise Failure(".env 文件不存在")
    text, rows, local = read_dotenv(path)
    if args.command != "pull" and RESERVED.intersection(local):
        raise Failure(".env 含平台令牌或项目标识保留键，请先移到独立引导配置中")
    state_path = path.with_name(path.name + ".tp-state")
    state_text, context, baseline, fingerprint = sync_history(client, prefix, args.env, state_path)
    matches = {}
    req = {"env_name": args.env}
    result = client.call(prefix + "sync/pull", req)
    remote = {r["var_key"]: r for r in result["variables"]}
    changes, updates, conflicts, locked = [], {}, [], []
    for key in sorted(local.keys() | remote.keys()):
        info = remote.get(key, {})
        server = info.get("value")
        if server is not None and key in local and local[key] == server:
            matches[key] = fingerprint(key, server)
            continue
        if info and not info["writable"] and server is None:
            locked.append(key)
            continue
        direction = args.command
        if direction == "sync":
            if key not in local:
                direction = "pull"
            elif server is None:
                direction = "push"
            elif baseline.get(key) == fingerprint(key, local[key]):
                direction = "pull"
            elif baseline.get(key) == fingerprint(key, server):
                direction = "push"
            elif args.prefer:
                direction = "pull" if args.prefer == "remote" else "push"
            else:
                conflicts.append(key)
                continue
        if direction == "pull" and server is not None:
            updates[key] = server
            matches[key] = fingerprint(key, server)
        if direction == "push" and key in local:
            if info and not info["writable"]:
                conflicts.append(key)
                continue
            matches[key] = fingerprint(key, local[key])
            changes.append(
                {
                    "var_key": key,
                    "value": local[key],
                    "id": info.get("id"),
                    "revision": info.get("revision"),
                    "visibility": "visible" if key in args.visible else "masked",
                }
            )
    if conflicts:
        raise Failure("值冲突或继承项不可覆盖，未写入 " + ", ".join(conflicts))
    summary = {"push": [c["var_key"] for c in changes], "pull": list(updates), "locked": locked}
    if not args.dry_run:
        if changes:
            client.call(prefix + "sync/push", {**req, "changes": changes})
        if updates:
            update_dotenv(path, text, rows, updates)
        new_state = json.dumps({"context": context, "matches": matches}, sort_keys=True) + "\n"
        if new_state != state_text:
            write_private(state_path, new_state, state_text)
    return summary


def redact_stream(src, dest, values):
    # Hold a suffix for matches split across pipe reads. Never decode application output.
    pattern = (
        re.compile(b"|".join(re.escape(v) for v in sorted(values, key=len, reverse=True))) if values else None
    )
    keep = max(map(len, values), default=1) - 1
    buf = b""
    while True:
        data = src.read1(65536)
        buf += data
        end = max(0, len(buf) - keep) if data else len(buf)
        pos = 0
        if pattern:
            for match in pattern.finditer(buf):
                if match.start() >= end:
                    break
                dest.write(buf[pos : match.start()] + b"[MASKED]")
                pos = match.end()
        dest.write(buf[pos:end])
        dest.flush()
        buf = buf[max(pos, end) :]
        if not data:
            return


def run_app(payload, command):
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        raise Failure("请在 run -- 后指定进程及参数")
    env = {k: v for k, v in os.environ.items() if k not in {"TP_TOKEN", "TP_TOKEN_FILE", "GITLAB_TOKEN"}}
    masks = set()
    with tempfile.TemporaryDirectory(prefix="tp-vars-") as folder:
        for item in payload["variables"]:
            key, value = item["var_key"], item["value"]
            if not KEY.fullmatch(key) or key in RESERVED:
                raise Failure("平台存在非法或保留变量名")
            if item["sensitive"] and value:
                masks.add(value.encode())
            if item["variable_type"] == "file":
                path = Path(folder) / key
                with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "wb") as f:
                    f.write(value.encode())
                value = str(path)
            env[key] = value
        env.update(TP_PROJECT_ID=payload["project_id"], TP_PROJECT_KEY=payload["project_key"])
        with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            old = {}
            for sig in (signal.SIGTERM, signal.SIGINT):
                old[sig] = signal.signal(sig, lambda signum, frame: proc.send_signal(signum))
            try:
                threads = [
                    threading.Thread(target=redact_stream, args=(src, dst.buffer, masks))
                    for src, dst in [(proc.stdout, sys.stdout), (proc.stderr, sys.stderr)]
                ]
                for thread in threads:
                    thread.start()
                code = proc.wait()
                for thread in threads:
                    thread.join()
                return code if code >= 0 else 128 - code
            finally:
                for sig, handler in old.items():
                    signal.signal(sig, handler)


def gitlab_variables(project_id: int):
    url = endpoint(os.environ["GITLAB_URL"])
    if not url.startswith("https://"):
        raise Failure("GitLab 导入需要 HTTPS")
    variables = []
    with httpx.Client(base_url=url, headers={"PRIVATE-TOKEN": os.environ["GITLAB_TOKEN"]}) as gitlab:
        page = "1"
        while page:
            res = gitlab.get(
                f"/api/v4/projects/{project_id}/variables", params={"per_page": 100, "page": page}
            )
            if res.status_code != 200:
                raise Failure(f"GitLab 读取失败 HTTP {res.status_code}")
            for var in res.json():
                hidden = var.get("hidden", False)
                visibility = "masked_and_hidden" if hidden else "masked" if var["masked"] else "visible"
                value = None if hidden else var.get("value")
                variables.append(
                    {
                        "var_key": var["key"],
                        "environments": [var["environment_scope"]],
                        "value": value,
                        "required": value is None,
                        "visibility": visibility,
                        "variable_type": var["variable_type"],
                        "protected": var["protected"],
                        "description": var.get("description") or "",
                        "expand": not var.get("raw", True),
                    }
                )
            page = res.headers.get("x-next-page")
    return variables


def bind(result):
    data = {k: result[k] for k in ("project_key", "project_id")}
    if BINDING.exists() and json.loads(BINDING.read_text()) != data:
        raise Failure("本地已绑定不同项目，拒绝覆盖")
    write_private(BINDING, json.dumps(data, indent=2) + "\n", BINDING.read_text() if BINDING.exists() else "")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    lookup = subs.add_parser("lookup")
    lookup.add_argument("key", nargs="?")
    lookup.add_argument("--bind", action="store_true")
    onboard = subs.add_parser("onboard")
    onboard.add_argument("manifest", type=Path)
    onboard.add_argument("--values-file", type=Path)
    onboard.add_argument("--bind", action="store_true")
    migrate = subs.add_parser("import-gitlab")
    migrate.add_argument("key")
    migrate.add_argument("gitlab_id", type=int)
    migrate.add_argument("--apply", action="store_true")
    for name in ("push", "pull", "sync", "run"):
        sub = subs.add_parser(name)
        sub.add_argument("--env", default=os.getenv("TP_ENV") or os.getenv("CI_ENVIRONMENT_NAME"))
        if name == "run":
            sub.add_argument("argv", nargs=argparse.REMAINDER)
        else:
            sub.add_argument("--file", type=Path, default=Path(".env"))
            sub.add_argument("--visible", action="append", default=[], metavar="KEY")
            sub.add_argument("--dry-run", action="store_true")
            if name == "sync":
                sub.add_argument("--prefer", choices=["local", "remote"])
    return parser.parse_args()


def execute(args, client):
    if args.command == "lookup":
        key = (
            args.key
            or os.getenv("TP_PROJECT_KEY")
            or (json.loads(BINDING.read_text())["project_key"] if BINDING.exists() else Path.cwd().name)
        )
        result = client.lookup(key)
    elif args.command == "onboard":
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        if args.bind and BINDING.exists():
            current = json.loads(BINDING.read_text())
            if (
                current["project_key"] != manifest["project_key"]
                or client.lookup(current["project_key"]) != current
            ):
                raise Failure("本地绑定与接入目标不一致，已停止")
        if args.values_file:
            if not args.values_file.is_file():
                raise Failure("变量文件不存在")
            _, _, values = read_dotenv(args.values_file)
            assigned = set()
            for row in manifest["variables"]:
                key = row["var_key"]
                if key in values:
                    if key in assigned:
                        raise Failure(f"{key} 有多份独立定义，不能从同一文件批量赋值")
                    row["value"] = values[key]
                    assigned.add(key)
        result = client.call("onboard", manifest)
    elif args.command == "import-gitlab":
        client.lookup(args.key)
        variables = gitlab_variables(args.gitlab_id)
        if not args.apply:
            return {
                "preview": [
                    {k: v for k, v in row.items() if k in ("var_key", "environments", "visibility")}
                    for row in variables
                ]
            }
        result = client.call("onboard", {"project_key": args.key, "name": args.key, "variables": variables})
    else:
        if not args.env:
            raise Failure("需要 --env 或 TP_ENV 指定环境")
        pid = os.getenv("TP_PROJECT_ID")
        if not pid and BINDING.is_file():
            pid = json.loads(BINDING.read_text())["project_id"]
        if not pid or not re.fullmatch(r"[a-f0-9]{32}", pid):
            raise Failure("需要 TP_PROJECT_ID 或已绑定的 .test-platform.json")
        prefix = f"projects/{pid}/"
        if args.command == "run":
            return run_app(client.call(prefix + "runtime", {"env_name": args.env}), args.argv)
        return synchronize(client, prefix, args)
    if getattr(args, "bind", False):
        bind(result)
    return result


def main():
    args = parse_args()
    try:
        client = Client(os.environ["TP_URL"], "" if args.command == "lookup" else token())
        result = execute(args, client)
        if isinstance(result, int):
            return result
        print(json.dumps(result, ensure_ascii=False))
    except Failure as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, KeyError, ValueError, TypeError, httpx.HTTPError, JWException):
        print("请检查连接、TP_URL、凭据、文件及参数格式", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
