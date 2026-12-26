"""Checks that the deploy files, the workflows and the docs that show them agree with each other."""
import ipaddress
import re
import subprocess
import tomllib
from pathlib import Path

import pytest
import uvicorn
import yaml
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from visuai_atelier import __version__
from visuai_atelier.config import Settings
from visuai_atelier.main import WORKER_WAIT_SECONDS
from visuai_atelier.models import services_with
from visuai_atelier.models.catalog import all_models, channels_at, providers_of

ROOT = Path(__file__).parent.parent
APP_PORT = "3060"
COMPOSE = ROOT / "docker-compose.example.yml"  # copied once to docker-compose.yml, which is the user's own


def env_example() -> dict[str, str]:
    values = {}
    for line in (ROOT / ".env.example").read_text("utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


@pytest.mark.parametrize("name", ["FOLDER_INBOX", "FOLDER_REFERENCES", "FOLDER_IMAGES", "FOLDER_ORIGINAL", "FOLDER_META"])
def test_env_example_folder_names_match_defaults(name):
    assert env_example()[name] == Settings.model_fields[name.lower()].default


@pytest.mark.parametrize("name", ["HOST_BASE_DIR", "HOST_DATA_DIR"])
def test_env_example_host_paths_are_relative(name):
    # Docker reads a bare name such as "data" as a named volume, not a folder.
    assert re.match(r"\.\.?/", env_example()[name])


PROXY_LINES = {"networks:", "  - npm_external-net", "  npm_external-net:",
               "    # created by NPMplus, so compose only joins it", "    external: true"}


def compose(with_proxy_network: bool = False) -> dict:
    """The example compose file as parsed YAML; optionally with the NPMplus lines entered."""
    lines = []
    for line in COMPOSE.read_text("utf-8").splitlines():
        found = re.match(r"^(\s*)# (.*)$", line)
        if with_proxy_network and found and found.group(2) in PROXY_LINES:
            line = found.group(1) + found.group(2)
        lines.append(line)
    return yaml.safe_load("\n".join(lines))


def test_app_port_is_the_same_everywhere():
    dockerfile = (ROOT / "Dockerfile").read_text("utf-8")
    assert compose()["services"]["atelier"]["ports"] == [f"{APP_PORT}:{APP_PORT}"]
    assert f"EXPOSE {APP_PORT}" in dockerfile
    assert f"--port {APP_PORT}" in dockerfile
    assert f"http://127.0.0.1:{APP_PORT}/healthz" in dockerfile


def test_the_app_stops_before_docker_kills_it():
    # Docker sends SIGKILL 10 s after SIGTERM; uvicorn waits for open requests, then the app for its jobs.
    requests = re.search(r"--timeout-graceful-shutdown (\d+)", (ROOT / "Dockerfile").read_text("utf-8")).group(1)
    assert int(requests) + WORKER_WAIT_SECONDS < 10


def test_long_addresses_reach_the_app():
    # Generate asks with the paths of all references; h11 takes 16 KB of address and headers by itself.
    found = re.search(r"--h11-max-incomplete-event-size (\d+)", (ROOT / "Dockerfile").read_text("utf-8"))
    assert found and int(found.group(1)) == 64 * 1024


def test_uvicorn_knows_every_option_of_the_image():
    command = (ROOT / "Dockerfile").read_text("utf-8").rsplit("\nCMD ", 1)[1]
    known = {option for parameter in uvicorn.main.params for option in (*parameter.opts, *parameter.secondary_opts)}
    assert set(re.findall(r"--[\w-]+", command)) <= known


def test_the_image_sets_the_mount_points():
    mounts = {volume.rsplit(":", 1)[1] for volume in compose()["services"]["atelier"]["volumes"]}
    dockerfile = (ROOT / "Dockerfile").read_text("utf-8")
    assert {re.search(rf"\b{name}=(\S+)", dockerfile).group(1) for name in ("BASE_DIR", "DATA_DIR")} == mounts
    assert not {"BASE_DIR", "DATA_DIR"} & env_example().keys()


def test_env_example_names_only_known_settings():
    compose_only = {"HOST_BASE_DIR", "HOST_DATA_DIR", "PUID", "PGID"}
    assert env_example().keys() - compose_only <= {name.upper() for name in Settings.model_fields}


def test_network_and_port_live_in_the_compose_file():
    text = COMPOSE.read_text("utf-8")
    for name in ("PROXY_NETWORK", "APP_PUBLISH"):
        assert name not in text
        assert name not in env_example()


def test_default_compose_uses_its_own_network():
    parsed = compose()
    assert "networks" not in parsed["services"]["atelier"]
    assert "networks" not in parsed


def test_entering_the_npm_network_keeps_the_port():
    parsed = compose(with_proxy_network=True)
    service = parsed["services"]["atelier"]
    assert service["networks"] == ["npm_external-net"]
    assert parsed["networks"] == {"npm_external-net": {"external": True}}
    assert service["ports"] == [f"{APP_PORT}:{APP_PORT}"]


def test_local_data_folder_stays_out_of_git_and_image():
    assert "/data/" in (ROOT / ".gitignore").read_text("utf-8").splitlines()
    assert "data" in (ROOT / ".dockerignore").read_text("utf-8").splitlines()


def test_docker_chooses_the_network():
    # A fixed subnet fails on hosts where it overlaps another network.
    assert "subnet" not in COMPOSE.read_text("utf-8")
    assert "ATELIER_SUBNET" not in env_example()


def default_proxy_trust() -> list[ipaddress.IPv4Network]:
    compose = COMPOSE.read_text("utf-8")
    value = re.search(r"\$\{FORWARDED_ALLOW_IPS:-([^}]*)\}", compose).group(1)
    return [ipaddress.ip_network(part) for part in value.split(",")]


@pytest.mark.parametrize("gateway", ["172.17.0.1", "172.30.80.1", "192.168.16.1", "10.10.0.1"])
def test_default_proxy_trust_covers_docker_networks(gateway):
    assert any(ipaddress.ip_address(gateway) in net for net in default_proxy_trust())


def test_default_proxy_trust_excludes_public_addresses():
    assert not any(ipaddress.ip_address("203.0.113.9") in net for net in default_proxy_trust())


OLD_NAME = re.compile("visu" + r"ail|visu\.ai\." + "l", re.IGNORECASE)  # split so this file does not match itself


IMAGE = "fardem/visuai-atelier"
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"


def test_compose_runs_the_current_release():
    service = compose()["services"]["atelier"]
    assert service["image"] == f"{IMAGE}:{__version__}"
    assert "build" not in service


def test_release_workflow_pushes_the_compose_image():
    workflow = yaml.safe_load(WORKFLOW.read_text("utf-8"))
    assert workflow["env"]["IMAGE"] == IMAGE
    # PyYAML reads the key "on" as True (YAML 1.1).
    assert workflow[True] == {"push": {"tags": ["v*"]}}


def test_every_pull_request_and_push_to_main_runs_the_tests():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text("utf-8"))
    assert workflow[True] == {"pull_request": None, "push": {"branches": ["main"]}}
    assert "timeout 600 pytest" in [step.get("run") for step in workflow["jobs"]["test"]["steps"]]
    browser = workflow["jobs"]["browser"]
    command = next(step["run"] for step in browser["steps"] if "pytest -m browser" in step.get("run", ""))
    files = []
    for part in browser["strategy"]["matrix"]["part"]:
        script = command.replace("${{ matrix.part }}", str(part)).replace("timeout 600 pytest -m browser", "echo")
        files += subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert sorted(files) == sorted(str(path.relative_to(ROOT)) for path in ROOT.glob("tests/browser/test_*.py"))


@pytest.mark.parametrize("name", ["Dockerfile", ".github/workflows/tests.yml", ".github/workflows/release.yml"])
def test_package_versions_are_pinned_wherever_the_app_is_installed(name):
    installs = [line for line in (ROOT / name).read_text("utf-8").splitlines() if "pip install" in line]
    assert installs and all("-c constraints.txt" in line for line in installs)


def test_constraints_meet_the_requirements():
    lines = [line.split("==") for line in (ROOT / "constraints.txt").read_text("utf-8").split()]
    pins = {canonicalize_name(name): version for name, version in lines}
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    for text in project["dependencies"] + sum(project["optional-dependencies"].values(), []):
        requirement = Requirement(text)
        assert requirement.specifier.contains(pins[canonicalize_name(requirement.name)]), text


def test_no_unused_server_packages():
    pins = {line.split("==")[0] for line in (ROOT / "constraints.txt").read_text("utf-8").split()}
    assert not {"httptools", "uvloop", "watchfiles", "websockets"} & pins
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    [uvicorn] = [requirement for requirement in map(Requirement, project["dependencies"]) if requirement.name == "uvicorn"]
    assert uvicorn.extras == set()


def test_docker_hub_description_follows_main():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "dockerhub-description.yml").read_text("utf-8"))
    assert workflow["env"]["IMAGE"] == IMAGE
    assert workflow[True]["push"] == {"branches": ["main"], "paths": ["DOCKERHUB.md"]}
    step = workflow["jobs"]["description"]["steps"][-1]["with"]
    assert step["readme-filepath"] == "./DOCKERHUB.md"
    assert len(step["short-description"].encode()) <= 100  # Docker Hub limit


def test_docker_hub_description_fits():
    # Docker Hub cuts the description after 25,000 bytes.
    assert len((ROOT / "DOCKERHUB.md").read_bytes()) < 25_000


def test_docs_show_the_compose_example():
    assert f"```yaml\n{COMPOSE.read_text('utf-8')}```" in (ROOT / "DOCKERHUB.md").read_text("utf-8")


def headings(path: str) -> list[tuple[int, str, str]]:
    """Level, heading and the text up to the next heading; a # in a code block is no heading."""
    parts, in_code = [], False
    for line in (ROOT / path).read_text("utf-8").splitlines():
        in_code ^= line.lstrip().startswith("```")
        if not in_code and (found := re.match(r"(#+) (.+)$", line)):
            parts.append((len(found[1]), found[2], ""))
        elif parts:
            level, heading, text = parts[-1]
            parts[-1] = (level, heading, f"{text}{line}\n")
    return parts


def chapter(path: str, name: str) -> str:
    """The text below a heading with its sections."""
    parts = headings(path)
    [start] = [index for index, (_, heading, _) in enumerate(parts) if heading == name]
    texts = [parts[start][2]]
    for level, heading, text in parts[start + 1:]:
        if level <= parts[start][0]:
            break
        texts += [heading, text]
    return "\n".join(texts)


def test_readme_models_match_the_catalog():
    rows = [tuple(cell.strip() for cell in line.strip("|").split("|"))
            for line in chapter("README.md", "Models").splitlines() if line.startswith("|")]
    head = ("Provider", "Model", "reAPI", "kie.ai", "BeatAPI")
    assert rows.count(head) == 2  # images and video

    def cell(model, service):
        if service not in services_with(model.family, model.variant):
            return "–"
        channels = channels_at(model, service)
        return "✓" if channels == ("standard",) else ", ".join(channels)

    expected = [(provider.label, model.label, *(cell(model, service) for service in ("reapi", "kie", "beatapi")))
                for kind in ("image", "video") for provider in providers_of(kind) for model in provider.models]
    assert len(expected) == len(all_models())
    assert [row for row in rows if row != head and set(row[0]) != {"-"}] == expected


def test_the_model_chapter_names_no_prices():
    assert not re.search(r"\$\s?\d|\d\s?\$|\d\s(?:US )?dollars?\b", chapter("README.md", "Models"))


def test_readme_links_lead_to_a_heading():
    marks = [re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for _, heading, _ in headings("README.md")]
    assert len(marks) == len(set(marks))  # GitHub would number the second one
    links = re.findall(r"\]\(#([^)]+)\)", (ROOT / "README.md").read_text("utf-8"))
    assert links and [link for link in links if link not in marks] == []


@pytest.mark.parametrize("doc", ["README.md", "DOCKERHUB.md", ".env.example", "docs/concept.md"])
def test_the_docs_name_no_removed_parts(doc):
    text = (ROOT / doc).read_text("utf-8")
    removed = ["REAPI_BASE_URL", "HANDOVER_BACKEND", "Upgrading from 0.8", "visuai_atelier.reapi.mcp"]
    assert [name for name in removed if name in text] == []


def test_the_concept_marks_what_is_not_built():
    for name in ("_APPROVED", "Beste Qualität"):
        assert [heading for _, heading, text in headings("docs/concept.md") if name in text] == ["Nicht gebaut"]
    assert "_trash/" in chapter("docs/concept.md", "4. Ordner")


def test_image_carries_the_license():
    assert "COPY pyproject.toml constraints.txt README.md LICENSE ./" in (ROOT / "Dockerfile").read_text("utf-8")


def test_deploy_files_use_the_project_name():
    compose = yaml.safe_load(COMPOSE.read_text("utf-8"))["services"]["atelier"]
    assert compose["container_name"] == "visuai-atelier"
    assert "visuai_atelier.main:create_app" in (ROOT / "Dockerfile").read_text("utf-8")
    assert 'name = "visuai-atelier"' in (ROOT / "pyproject.toml").read_text("utf-8")


def test_marker_file_has_the_project_name():
    assert Settings.model_fields["base_dir_marker"].default == ".visuai-atelier"
    assert env_example()["BASE_DIR_MARKER"] == ".visuai-atelier"


def test_old_name_is_gone():
    # The history keeps the old name: earlier changelog entries, specs and plans.
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    current = [name for name in files if name != "CHANGELOG.md" and not name.startswith("docs/superpowers/")
               and not name.endswith((".png", ".webp", ".ico", ".woff2", ".min.js"))]
    assert [name for name in current if OLD_NAME.search((ROOT / name).read_text("utf-8"))] == []


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def test_compose_file_is_the_users_own():
    # Like .env: the repository ships an example, the real file is ignored, so git pull never touches it.
    assert git("ls-files", "docker-compose.yml").stdout == ""
    assert git("check-ignore", "-q", "docker-compose.yml").returncode == 0
    assert git("ls-files", "docker-compose.example.yml").stdout.strip() == "docker-compose.example.yml"


def test_env_example_has_no_reapi_values():
    assert not [key for key in env_example() if key.startswith("REAPI_")]


def test_compose_no_longer_says_there_is_no_login():
    assert "no login of its own" not in COMPOSE.read_text("utf-8")


def test_changelog_lists_the_current_version():
    assert f"## [{__version__}]" in (ROOT / "CHANGELOG.md").read_text("utf-8")
