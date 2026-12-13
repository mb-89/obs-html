"""obs-html serve --live: the vault watched, the artifact rebuilt and the page told by server-sent
events (spec/cli.md, Serving live; artifact-ui.md, Live connection owns the page's side).

Reader: whoever changes how serve --live watches a vault, rebuilds its artifact or what it sends.

The vault is a manifest and one note with front matter. The server polls every 20 ms
(``execution.serveLivePollMilliseconds`` from a --config file); each test reads the event stream as
a page would, over loopback only, and every read is bounded by serving.WAIT (test/serving.py).
"""
import http.client
import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

import serving
from obs_html.artifact_data import decode_artifact_data

SOURCE = "obs-html serve"
MANIFEST = """---
title: Live vault
obsHtml:
  layout: app
---

- [[queue|Queue]]
"""
NOTE = """---
status: {status}
---

# Queue

{text}
"""


def _vault(tmp_path: Path) -> tuple[Path, Path, Path]:
    """The vault's manifest, its note, and the settings file that makes the server poll every 20 ms."""
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "manifest.md").write_text(MANIFEST, encoding="utf-8")
    (vault / "queue.md").write_text(NOTE.format(status="open", text="The queue."), encoding="utf-8")
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"execution": {"serveLivePollMilliseconds": 20}}), encoding="utf-8")
    return vault / "manifest.md", vault / "queue.md", settings


class _Stream:
    """The event stream of a served page, read one event at a time, each read bounded."""

    def __init__(self, url: str, token: str | None, last_event_id: str | None = None) -> None:
        address = urlsplit(url)
        self.connection = http.client.HTTPConnection(address.hostname, address.port, timeout=serving.WAIT)
        headers = {"Accept": "text/event-stream", **({"Last-Event-ID": last_event_id} if last_event_id else {})}
        query = "" if token is None else f"?obs-live={token}"
        self.connection.request("GET", f"/obs-events{query}", headers=headers)
        self.response = self.connection.getresponse()

    def event(self) -> dict:
        """The next event's fields: its type, id and data, comments left out."""
        fields: dict[str, str] = {}
        while True:
            line = self.response.readline().decode("utf-8")
            assert line, "the stream ended"
            line = line.rstrip("\n")
            if not line:
                if "data" in fields:  # A block without data, such as retry alone, dispatches no event.
                    return fields
                fields = {}
                continue
            if line.startswith(":"):
                continue
            name, _, value = line.partition(":")
            fields[name] = value.removeprefix(" ")

    def comment(self) -> str:
        """The next comment line's text, which a browser's EventSource ignores; events before it fail."""
        while True:
            line = self.response.readline().decode("utf-8")
            assert line, "the stream ended"
            line = line.rstrip("\n")
            if line.startswith(": ") and line != ": open":
                return line[2:]
            assert not line or line.startswith((":", "retry:")), f"an event came before the comment: {line}"

    def close(self) -> None:
        self.connection.close()


def _token(url: str) -> str:
    query = dict(part.split("=", 1) for part in urlsplit(url).query.split("&"))
    assert query["obs-live"] == query["obs-answers"], "one token, as obs-answers carries it"
    return query["obs-live"]


def test_a_front_matter_change_sends_rows_and_any_other_change_rebuilt(tmp_path: Path) -> None:
    manifest, note, settings = _vault(tmp_path)
    artifact = tmp_path / "app.html"
    served = serving.started(artifact, "--live", manifest, "--config", settings)
    try:
        token = _token(served.url)
        assert decode_artifact_data(artifact.read_text(encoding="utf-8"))["reading"]["layout"] == "app", \
            "serve --live builds the artifact when it starts"
        stream = _Stream(served.url, token)
        assert stream.response.status == 200
        assert stream.response.getheader("Content-Type").startswith("text/event-stream")
        note.write_text(NOTE.format(status="done", text="The queue."), encoding="utf-8")
        rows = stream.event()
        assert rows["event"] == "rows" and rows["id"] == "1"
        data = json.loads(rows["data"])
        assert [{key: change[key] for key in ("slug", "fields")} for change in data["changes"]] == [
            {"slug": "queue", "fields": {"status": "done"}}]
        assert set(data["changes"][0]["fieldsHtml"]) <= {"status"}, "each changed field's display, where it has one"
        assert "timestamp" in data["generation"]
        model = decode_artifact_data(artifact.read_text(encoding="utf-8"))
        assert next(n for n in model["notes"] if n["slug"] == "queue")["frontmatter"]["status"] == "done"
        note.write_text(NOTE.format(status="done", text="A new paragraph."), encoding="utf-8")
        assert stream.event() == {"event": "rebuilt", "id": "2", "data": "{}"}
        model = decode_artifact_data(artifact.read_text(encoding="utf-8"))
        assert "A new paragraph." in next(n for n in model["notes"] if n["slug"] == "queue")["html"]
        stream.close()
        late = _Stream(served.url, token, last_event_id="1")
        assert late.event() == {"event": "rebuilt", "id": "2", "data": "{}"}, "a client that missed a build reloads"
        late.close()
    finally:
        served.stop()
    assert sorted(path.name for path in tmp_path.iterdir()) == ["app.html", "settings.json", "vault"]


def test_the_stream_refuses_a_request_without_the_token(tmp_path: Path) -> None:
    manifest, _, settings = _vault(tmp_path)
    served = serving.started(tmp_path / "app.html", "--live", manifest, "--config", settings)
    try:
        for token in (None, "wrong"):
            stream = _Stream(served.url, token)
            assert stream.response.status == 403
            assert json.loads(stream.response.read())["error"].startswith(f"{SOURCE}: obs-live: ")
            stream.close()
    finally:
        served.stop()


def test_a_failed_build_is_named_keeps_the_artifact_and_sends_no_event(tmp_path: Path) -> None:
    manifest, note, settings = _vault(tmp_path)
    artifact = tmp_path / "app.html"
    served = serving.started(artifact, "--live", manifest, "--config", settings)
    try:
        before = artifact.read_bytes()
        stream = _Stream(served.url, _token(served.url))
        manifest.write_text(MANIFEST.replace("layout: app", "layout: sideways"), encoding="utf-8")
        comment = stream.comment()
        assert comment.startswith("build failed: ") and "obsHtml.layout" in comment
        assert artifact.read_bytes() == before
        manifest.write_text(MANIFEST, encoding="utf-8")
        note.write_text(NOTE.format(status="done", text="The queue."), encoding="utf-8")
        event = stream.event()
        assert event["event"] in {"rows", "rebuilt"} and event["id"] == "1", "a failed build counts no event"
        stream.close()
    finally:
        served.stop()
    assert f"{SOURCE}: --live: " in served.stderr.getvalue() and "obsHtml.layout" in served.stderr.getvalue()


@pytest.mark.parametrize("arguments, field", [
    (["{artifact}", "--live", "missing.md"], "--live"),
    (["{artifact}", "--live", "{manifest}", "--wait"], "--wait"),
], ids=["missing-manifest", "live-with-wait"])
def test_invalid_live_arguments_name_their_field(tmp_path: Path, arguments: list[str], field: str) -> None:
    manifest, _, _ = _vault(tmp_path)
    values = {"{artifact}": str(tmp_path / "app.html"), "{manifest}": str(manifest)}
    completed = serving.run(*(values.get(item, item) for item in arguments))
    assert completed.returncode == 2
    assert f"\n{SOURCE}: {field}: " in f"\n{completed.stderr}", completed.stderr
