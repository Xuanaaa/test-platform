import io
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.config import settings
from app.config_keys import initialize, load_keys
from app.database import SessionLocal
from app.main import app
from app.models import ConfigToken, ConfigVariable
from app.services.config_permissions import ConfigPermissions, get_config_permissions
from app.services.variables import migrate_legacy
from fastapi.testclient import TestClient
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).parents[2] / ".agents/skills/test-platform/scripts"))
import tp  # noqa: E402


@pytest.fixture(scope="module")
def platform():
    path = settings.config_key_file
    initialize(path)
    with TestClient(app, base_url="https://testserver") as transport:

        def client(token):
            return tp.Client("", token, transport)

        assert not path.with_name("admin.token").exists()
        provision = client(path.with_name("provision.token").read_text().strip())
        yield SimpleNamespace(web=client(""), provision=provision, client=client, http=transport)


@pytest.fixture
def project(platform):
    info = platform.provision.call("onboard", {"project_key": uuid4().hex, "name": "集成测试"})
    pid = info["project_id"]
    prefix = f"projects/{pid}/"

    def call(route, data=None):
        return platform.web.call(prefix + route, data or {})

    def grant(purpose="runtime", env_name="stage", protected=False):
        raw = call(
            "tokens/issue", {"name": "test", "purpose": purpose, "env_name": env_name, "protected": protected}
        )
        return platform.client(raw["token"])

    return SimpleNamespace(id=pid, prefix=prefix, key=info["project_key"], call=call, grant=grant)


def values(project, client, env="stage"):
    result = client.call(project.prefix + "runtime", {"env_name": env})
    return {v["var_key"]: v["value"] for v in result["variables"]}


def test_security_and_no_plaintext(platform, project):
    secret = "nonpublic-Pass42"
    http = platform.http
    path = "/api/v1/config/" + project.prefix + "variables/save"
    assert http.get("http://testserver/api/v1/config/public-key").status_code == 403
    assert http.get("/api/v1/config/public-key").headers["cache-control"] == "no-store"
    assert http.post(path, json={"sealed": "x"}).status_code == 400
    for payload in [{"value": secret}, {"sealed": secret}, {"sealed": 123, "value": secret}]:
        res = http.post(path, json=payload)
        assert res.status_code in (400, 422) and secret not in res.text
    assert http.get(f"/api/v1/projects/{project.id}/env-vars").status_code == 404

    sent, received = [], []
    http.event_hooks["request"].append(lambda r: sent.append(r.content))
    http.event_hooks["response"].append(lambda r: received.append(r.read()))
    try:
        data = {"var_key": "PASSWORD", "value": secret, "visibility": "masked_and_hidden"}
        created = project.call("variables/save", data)
        assert secret not in str(created)
        ref = {"id": created["id"], "revision": created["revision"]}
        assert secret not in str(project.call("variables/list"))
        assert secret not in str(
            project.grant("sync").call(project.prefix + "sync/pull", {"env_name": "stage"})
        )
        with pytest.raises(tp.Failure, match="403"):
            project.call("variables/reveal", ref)
        with pytest.raises(tp.Failure, match="409"):
            project.call("variables/save", {**data, **ref, "visibility": "visible"})
        assert values(project, project.grant())["PASSWORD"] == secret
        assert all(secret.encode() not in body for body in sent + received)
    finally:
        http.event_hooks["request"].pop()
        http.event_hooks["response"].pop()
    with SessionLocal() as db:
        assert secret not in db.get(ConfigVariable, created["id"]).encrypted_value
    with pytest.raises(tp.Failure, match="422") as exc:
        project.call("variables/save", {**data, "var_key": "X", "value": secret + " invalid"})
    assert secret not in str(exc.value)
    project.call("variables/delete", ref)
    assert "PASSWORD" not in values(project, project.grant())


def test_scopes_flags_edits_and_conflicts(platform, project):
    def save(value, **args):
        return project.call(
            "variables/save", {"var_key": "API", "visibility": "visible", "value": value, **args}
        )

    global_item = save("global", scope="global")
    specific = save("global-stage", scope="global", environments=["stage", "test"])
    try:
        runner = project.grant()
        assert values(project, runner)["API"] == "global-stage"
        assert values(project, project.grant(env_name="other"), "other")["API"] == "global"
        save("project")
        assert values(project, runner)["API"] == "project"
        shared = save("multi", environments=["stage", "test"])
        assert values(project, runner)["API"] == "multi"
        with pytest.raises(tp.Failure, match="409"):
            save("overlap", environments=["test", "qa"])
        ref = {"id": shared["id"], "revision": shared["revision"]}
        save("next", environments=["test", "qa"], **ref)
        assert values(project, runner)["API"] == "project"
        with pytest.raises(tp.Failure, match="409"):
            project.call("variables/delete", ref)
        secret = save("sensitive", var_key="MASK", visibility="masked", protected=True)
        assert "MASK" not in values(project, runner)
        assert values(project, project.grant(protected=True))["MASK"] == "sensitive"
        assert project.call("variables/reveal", {"id": secret["id"], "revision": 1})["value"] == "sensitive"
        save("$API/${API}/$$", var_key="URL", expand=True)
        assert values(project, runner)["URL"] == "project/project/$"
        save("$LOOP", var_key="LOOP", expand=True)
        with pytest.raises(tp.Failure, match="409"):
            values(project, runner)
    finally:
        for row in [global_item, specific]:
            project.call("variables/delete", {"id": row["id"], "revision": row["revision"]})


def test_onboarding_required_is_atomic_and_retry_safe(platform, project):
    onboard = platform.provision
    req = {
        "project_key": project.key,
        "name": "忽略改名",
        "variables": [{"var_key": "DB_PASS", "required": True, "environments": ["stage"]}],
    }
    assert onboard.call("onboard", req)["missing"] == ["DB_PASS"]
    assert onboard.call("onboard", req)["skipped"] == ["DB_PASS"]
    assert onboard.lookup(project.key)["project_id"] == project.id
    with pytest.raises(tp.Failure, match="409"):
        values(project, project.grant())
    sync = project.grant("sync")

    def sync_call(route, **kwargs):
        return sync.call(project.prefix + "sync/" + route, {"env_name": "stage", **kwargs})

    row = sync_call("pull")["variables"][0]
    change = {"id": row["id"], "revision": row["revision"], "var_key": "DB_PASS", "value": "test-secret"}
    sync_call("push", changes=[change])
    with pytest.raises(tp.Failure, match="409"):
        sync_call("push", changes=[{"var_key": "BEFORE", "value": "rollback"}, change])
    assert values(project, project.grant()) == {"DB_PASS": "test-secret"}
    req["variables"][0]["value"] = "replacement"
    assert onboard.call("onboard", req)["missing"] == []
    assert values(project, project.grant()) == {"DB_PASS": "test-secret"}
    key = uuid4().hex
    with pytest.raises(tp.Failure, match="422"):
        onboard.call("onboard", {"project_key": key, "name": "bad", "variables": [{"var_key": "BAD"}]})
    with pytest.raises(tp.Failure, match="404"):
        onboard.lookup(key)


def test_token_boundaries(platform, project):
    runner = project.grant()
    sync = project.grant("sync")
    for client in [platform.provision, sync, runner]:
        with pytest.raises(tp.Failure, match="403"):
            client.call(project.prefix + "variables/list", {})
    with pytest.raises(tp.Failure, match="403"):
        values(project, runner, "prod")
    with pytest.raises(tp.Failure, match="403"):
        values(project, sync)
    with pytest.raises(tp.Failure, match="403"):
        runner.call("projects/wrong/runtime", {"env_name": "stage"})
    with pytest.raises(tp.Failure, match="422"):
        runner.call(project.prefix + "runtime", {"env_name": "stage", "protected": True})
    tokens = project.call("tokens/list")["tokens"]
    assert runner.bearer not in str(tokens)
    with SessionLocal() as db:
        stored = db.get(ConfigToken, tokens[0]["id"])
        assert stored.digest not in (runner.bearer, sync.bearer)
    for row in tokens:
        project.call("tokens/revoke", {"id": row["id"]})
    with pytest.raises(tp.Failure, match="401"):
        values(project, runner)


def test_cli_dotenv_roundtrip(project, tmp_path):
    path = tmp_path / ".env"
    path.write_text("# local\nBASE='x'\nPASS='secret-123'\n")
    args = SimpleNamespace(
        file=path, command="sync", visible=["BASE"], prefer=None, env="stage", dry_run=False
    )
    sync = project.grant("sync")

    def run():
        return tp.synchronize(sync, project.prefix, args)

    assert run()["push"] == ["BASE", "PASS"]
    row = next(v for v in project.call("variables/list")["variables"] if v["var_key"] == "BASE")
    value = "space # ' \\ $PASS\nsecond"
    project.call(
        "variables/save",
        {
            "var_key": "BASE",
            "value": value,
            "visibility": "visible",
            "environments": ["stage"],
            "id": row["id"],
            "revision": row["revision"],
        },
    )
    assert run()["pull"] == ["BASE"]
    assert tp.read_dotenv(path)[2]["BASE"] == value
    state = tmp_path / ".env.tp-state"
    assert "secret-123" not in state.read_text() and sync.bearer not in state.read_text()
    path.write_text("# local\nBASE=local\nPASS='secret-123'\n")
    assert run()["push"] == ["BASE"]
    assert values(project, project.grant())["BASE"] == "local"
    path.write_text("# local\nBASE=local-2\nPASS='secret-123'\n")
    project.call(
        "variables/save",
        {
            "var_key": "BASE",
            "value": "remote",
            "visibility": "visible",
            "environments": ["stage"],
            "id": row["id"],
            "revision": 3,
        },
    )
    with pytest.raises(tp.Failure, match="BASE"):
        run()
    args.prefer = "remote"
    assert run()["pull"] == ["BASE"]
    assert tp.read_dotenv(path)[2]["BASE"] == "remote"
    assert path.read_text().startswith("# local") and path.stat().st_mode & 0o777 == 0o600
    assert not run()["push"]
    project.call(
        "variables/save", {"var_key": "PRIVATE", "value": "hiddenvalue", "visibility": "masked_and_hidden"}
    )
    assert run()["locked"] == ["PRIVATE"]
    assert "hiddenvalue" not in path.read_text()
    path.write_text("BASE=x\nBASE=y")
    with pytest.raises(tp.Failure):
        run()


def test_legacy_migration_and_masking(platform, project):
    storage = load_keys(settings.config_key_file).storage
    with SessionLocal.begin() as db:
        assert migrate_legacy(db, storage) == 0
        db.execute(
            text(
                "CREATE TABLE tp_project_env_var (id TEXT PRIMARY KEY, project_id TEXT,"
                "env_name TEXT, var_key TEXT, var_value TEXT, is_secret BOOLEAN, description TEXT)"
            )
        )
        db.execute(
            text("INSERT INTO tp_project_env_var VALUES ('1',:id,'stage','OLD','short',1,'')"),
            {"id": project.id},
        )
    with SessionLocal.begin() as db:
        assert migrate_legacy(db, storage) == 1
    with SessionLocal.begin() as db:
        assert not db.scalar(text("SELECT count(*) FROM tp_project_env_var"))
        assert migrate_legacy(db, storage) == 0
    assert project.call("variables/list")["variables"][0]["visibility"] == "masked_and_hidden"
    assert values(project, project.grant())["OLD"] == "short"
    out = io.BytesIO()
    tp.redact_stream(io.BytesIO(b"a" * 65533 + b"secret\nsecret"), out, {b"secret"})
    assert out.getvalue() == b"a" * 65533 + b"[MASKED]\n[MASKED]"


def test_gitlab_signed_job_and_binding(platform, project, monkeypatch):
    import time

    import jwt
    from app.services import config_security
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    issuer = "https://gitlab.example.org"
    monkeypatch.setattr(settings, "config_gitlab_issuer", issuer)
    monkeypatch.setattr(settings, "config_gitlab_audience", "test-platform")
    provider = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key()))
    monkeypatch.setattr(config_security, "gitlab_keys", lambda url: provider)

    def job(**changes):
        now = int(time.time())
        claims = {
            "iss": issuer,
            "aud": "test-platform",
            "sub": "project_path:team/project",
            "iat": now,
            "exp": now + 300,
            "ref_protected": "true",
            "environment": "stage",
            "project_id": "1234",
            "job_project_id": "1234",
            **changes,
        }
        return platform.client(jwt.encode(claims, key, algorithm="RS256"))

    binding = {"gitlab_id": "1234", "env_name": "stage"}
    project.call("variables/save", {"var_key": "DEPLOY", "value": "only-trusted", "protected": True})
    with pytest.raises(tp.Failure, match="403"):
        values(project, job())
    project.call("gitlab/bind", binding)
    assert values(project, job()) == {"DEPLOY": "only-trusted"}
    for invalid in [
        {"aud": "other"},
        {"iss": "other"},
        {"exp": 1},
        {"job_project_id": "99"},
        {"ref_protected": "false"},
        {"environment": "prod"},
    ]:
        with pytest.raises(tp.Failure, match="401|403"):
            values(project, job(**invalid))
    project.call("gitlab/unbind", binding)
    project.call("gitlab/bind", {**binding, "protected_only": False})
    assert values(project, job(ref_protected=False)) == {}
    with pytest.raises(tp.Failure, match="403"):
        platform.provision.call("onboard", {"project_key": project.key, "name": "x", "gitlab": [binding]})


def test_sync_protection_and_current_runtime(project):
    secret = project.call(
        "variables/save",
        {
            "var_key": "ONLY",
            "value": "hidden-001",
            "visibility": "masked_and_hidden",
            "environments": ["stage"],
        },
    )
    project.call(
        "variables/save", {"var_key": "SHARED", "value": "shared-123", "environments": ["stage", "prod"]}
    )
    project.call(
        "variables/save",
        {"var_key": "PROTECTED", "value": "protected-123", "protected": True, "environments": ["stage"]},
    )
    runner = project.grant()
    sync = project.grant("sync")
    items = sync.call(project.prefix + "sync/pull", {"env_name": "stage"})["variables"]
    assert all(not item["writable"] for item in items)
    assert "hidden-001" not in str(items) and "protected-123" not in str(items)
    for item in items:
        change = {k: item[k] for k in ("var_key", "id", "revision")}
        with pytest.raises(tp.Failure, match="403"):
            sync.call(
                project.prefix + "sync/push",
                {"env_name": "stage", "changes": [{**change, "value": "changed-value"}]},
            )
    assert values(project, runner)["ONLY"] == "hidden-001"
    project.call(
        "variables/save",
        {
            "id": secret["id"],
            "revision": secret["revision"],
            "var_key": "ONLY",
            "value": "hidden-002",
            "visibility": "masked_and_hidden",
            "environments": ["stage"],
        },
    )
    assert values(project, runner)["ONLY"] == "hidden-002"


def test_child_env_file_cleanup_logs_and_exit_status(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("TP_TOKEN", "parent-only")
    monkeypatch.setenv("TP_TOKEN_FILE", "private.token")
    file_log = tmp_path / "file-path"
    code = """
from pathlib import Path
import os, sys
assert "TP_TOKEN" not in os.environ and "TP_TOKEN_FILE" not in os.environ
assert os.environ["TP_PROJECT_KEY"] == "demo"
cert = Path(os.environ["CERT"])
assert cert.stat().st_mode & 0o777 == 0o600
Path(sys.argv[1]).write_text(str(cert))
print(os.environ["SECRET"])
print(cert.read_text(), file=sys.stderr)
sys.exit(16)
"""
    payload = {
        "project_id": uuid4().hex,
        "project_key": "demo",
        "variables": [
            {"var_key": "CERT", "value": "private-file", "variable_type": "file", "sensitive": True},
            {"var_key": "SECRET", "value": "secret-content", "variable_type": "env_var", "sensitive": True},
        ],
    }
    assert tp.run_app(payload, [sys.executable, "-c", code, str(file_log)]) == 16
    assert not Path(file_log.read_text()).exists()
    captured = capsys.readouterr()
    assert captured.out == captured.err == "[MASKED]\n"


def test_gitlab_import_preview_pagination_and_hidden(platform, project, monkeypatch):
    import httpx

    monkeypatch.setenv("GITLAB_URL", "https://gitlab.example.org")
    monkeypatch.setenv("GITLAB_TOKEN", "source-token")
    real_client = httpx.Client

    def source(request):
        assert request.headers["PRIVATE-TOKEN"] == "source-token"
        assert request.url.path == "/api/v4/projects/42/variables"
        page = request.url.params["page"]
        row = {
            "key": "PASS" if page == "1" else "CERT",
            "environment_scope": "stage",
            "masked": True,
            "raw": True,
            "value": "not-in-preview",
            "variable_type": "env_var" if page == "1" else "file",
            "hidden": page == "1",
            "protected": True,
        }
        return httpx.Response(200, json=[row], headers={"x-next-page": "2" if page == "1" else ""})

    monkeypatch.setattr(
        tp.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(source), **kw)
    )
    args = SimpleNamespace(command="import-gitlab", key=project.key, gitlab_id=42, apply=False)
    preview = tp.execute(args, platform.provision)
    assert len(preview["preview"]) == 2 and "not-in-preview" not in str(preview)
    assert not project.call("variables/list")["variables"]
    args.apply = True
    result = tp.execute(args, platform.provision)
    assert result["missing"] == ["PASS"]
    rows = {v["var_key"]: v for v in project.call("variables/list")["variables"]}
    assert rows["PASS"]["visibility"] == "masked_and_hidden" and not rows["PASS"]["configured"]
    assert rows["CERT"]["protected"] and rows["CERT"]["variable_type"] == "file"


def test_reserved_keys_rejected_without_partial_sync(project, tmp_path):
    path = tmp_path / ".env"
    path.write_text("OK=demo\nTP_TOKEN=reserved-token\n")
    args = SimpleNamespace(file=path, command="sync", visible=["OK"], env="stage", dry_run=False)
    with pytest.raises(tp.Failure, match="保留键"):
        tp.synchronize(project.grant("sync"), project.prefix, args)
    with pytest.raises(tp.Failure, match="422"):
        project.call("variables/save", {"var_key": "TP_PROJECT_ID", "value": "reserved-token"})
    assert not project.call("variables/list")["variables"]


def test_open_management_and_separate_machine_credentials(platform, project):
    permissions = project.call("variables/list")["permissions"]
    assert permissions == {
        "read": True, "write_project": True, "write_global": True,
        "reveal_project": True, "reveal_global": True, "manage_access": True,
    }
    for route in ["onboard", project.prefix + "runtime", project.prefix + "sync/pull", project.prefix + "sync/push"]:
        response = platform.http.post("/api/v1/config/" + route, json={"sealed": "x"})
        assert response.status_code == 401
    for route in ["variables/list", "tokens/issue", "gitlab/bind"]:
        with pytest.raises(tp.Failure, match="403"):
            platform.client("invalid-token").call(project.prefix + route, {})


def test_platform_permission_adapter_and_scope_checks(platform, project, monkeypatch):
    shared = project.call("variables/save", {"scope": "global", "var_key": "SHARED_API", "value": "global-secret"})
    shared_ref = {"id": shared["id"], "revision": shared["revision"]}
    local = project.call("variables/save", {"var_key": "LOCAL_API", "value": "local-secret"})
    local_ref = {"id": local["id"], "revision": local["revision"]}
    other = platform.provision.call("onboard", {"project_key": uuid4().hex, "name": "Other"})
    grants = {project.id: ConfigPermissions(read=True)}

    def permissions(project_id: str):
        return grants.get(project_id, ConfigPermissions())

    try:
        with monkeypatch.context() as overrides:
            overrides.setitem(app.dependency_overrides, get_config_permissions, permissions)
            result = project.call("variables/list")
            assert result["permissions"] == grants[project.id].model_dump()
            assert "global-secret" not in str(result) and "local-secret" not in str(result)
            with pytest.raises(tp.Failure, match="403"):
                platform.web.call(f"projects/{other['project_id']}/variables/list", {"read": True})
            for route, data in [
                ("variables/save", {"var_key": "NEW", "value": "new-secret"}),
                ("variables/delete", local_ref),
                ("variables/reveal", local_ref),
                ("tokens/issue", {"purpose": "runtime", "env_name": "prod", "name": "blocked"}),
                ("tokens/list", {}),
                ("tokens/revoke", {"id": "missing"}),
                ("gitlab/bind", {"gitlab_id": "42", "env_name": "prod"}),
                ("gitlab/unbind", {"gitlab_id": "42", "env_name": "prod"}),
            ]:
                with pytest.raises(tp.Failure, match="403"):
                    project.call(route, data)

            grants[project.id] = ConfigPermissions(read=True, write_project=True, reveal_project=True)
            assert project.call("variables/reveal", local_ref)["value"] == "local-secret"
            project.call("variables/save", {"var_key": "NEW", "value": "new-secret"})
            for route, data in [
                ("variables/save", {"scope": "global", "var_key": "OTHER", "value": "no-change"}),
                ("variables/save", {**shared_ref, "scope": "project", "var_key": "SHARED_API", "value": "no-change"}),
                ("variables/delete", shared_ref),
                ("variables/reveal", shared_ref),
            ]:
                with pytest.raises(tp.Failure, match="403"):
                    project.call(route, data)
            grants[project.id] = ConfigPermissions()
            with pytest.raises(tp.Failure, match="403"):
                project.call("variables/list")
    finally:
        project.call("variables/delete", shared_ref)


def test_register_project_and_repo_binding_positive_and_negative(platform, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    key = "init-" + uuid4().hex[:10]
    repo_key = key + "-e2e"

    # Positive: create project + bind + register repo in one call, then verify idempotent repeat
    args = SimpleNamespace(
        command="register-project",
        key=key,
        name="自动接入产品",
        description="初始化测试",
        bind=True,
        repo_key=repo_key,
        git_url=f"https://gitlab.example.com/qa/{repo_key}.git",
        branch="main",
        gitlab_id="8801",
        sdk_version="1.0.0",
    )
    first = tp.execute(args, platform.web)
    assert first["created"] is True
    assert first["project_key"] == key
    assert first["repo"]["created"] is True
    assert first["repo"]["repo_key"] == repo_key

    binding = tp.BINDING.read_text()
    assert key in binding and first["project_id"] in binding
    assert "token" not in binding.lower()

    second = tp.execute(args, platform.web)
    assert second["created"] is False
    assert second["project_id"] == first["project_id"]
    assert second["repo"]["created"] is False

    # Positive: standalone register-repo reads .test-platform.json automatically
    extra_repo = SimpleNamespace(
        command="register-repo",
        repo_key=repo_key + "-web",
        git_url="",
        branch="develop",
        gitlab_id="",
        sdk_version="1.0.0",
        lint_status="PASS",
    )
    created_extra = tp.execute(extra_repo, platform.web)
    assert created_extra["created"] is True and created_extra["project_id"] == first["project_id"]

    # Negative: refusing to overwrite existing .test-platform.json with a different project
    other_key = "other-" + uuid4().hex[:10]
    conflict_proj = SimpleNamespace(
        command="register-project",
        key=other_key,
        name="另一个项目",
        description="",
        bind=True,
        repo_key=None,
    )
    with pytest.raises(tp.Failure, match="已绑定不同项目"):
        tp.execute(conflict_proj, platform.web)

    # Negative: registering an already-claimed repo_key under a different project returns 409
    other_created = platform.web.ensure_project(other_key, "另一个项目")
    with pytest.raises(tp.Failure, match="409"):
        platform.web.register_repo(other_created["project_id"], repo_key)

    # Negative: invalid project_key / repo_key rejected client-side
    with pytest.raises(tp.Failure, match="不合法"):
        platform.web.ensure_project("bad key!", "名称")
    with pytest.raises(tp.Failure, match="不合法"):
        platform.web.register_repo(first["project_id"], "../escape")


def test_onboard_with_repo_registration(platform, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    key = "onb-" + uuid4().hex[:10]
    repo_key = key + "-e2e"
    manifest = tmp_path / "onboarding.json"
    manifest.write_text(
        f'{{"project_key":"{key}","name":"接入项目","variables":['
        '{"var_key":"BASE_URL","environments":["staging"],"visibility":"visible","required":true}'
        "]}",
        encoding="utf-8",
    )
    args = SimpleNamespace(
        command="onboard",
        manifest=manifest,
        values_file=None,
        bind=True,
        repo_key=repo_key,
        git_url=f"https://gitlab.example.com/qa/{repo_key}.git",
        branch="main",
        gitlab_id="",
        sdk_version="1.0.0",
    )
    res = tp.execute(args, platform.provision)
    assert res["created"] is True
    assert res["added"] == ["BASE_URL"]
    assert res["missing"] == ["BASE_URL"]
    assert res["repo"]["created"] is True and res["repo"]["repo_key"] == repo_key
    assert tp.BINDING.exists()
