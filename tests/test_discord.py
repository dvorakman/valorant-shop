import httpx

from valorant_shop import discord

PAYLOAD = {"content": "daily shop", "embeds": []}


class _FakeClient:
    """Minimal httpx.Client stand-in that records one request."""

    def __init__(self, status: int, recorded: list):
        self.status = status
        self.recorded = recorded

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def _record(self, method, url, **kwargs):
        self.recorded.append((method, url, kwargs))
        return httpx.Response(self.status, json={"id": "123"}, request=httpx.Request(method, url))

    def post(self, url, **kw):
        return self._record("POST", url, **kw)

    def patch(self, url, **kw):
        return self._record("PATCH", url, **kw)

    def delete(self, url, **kw):
        return self._record("DELETE", url, **kw)


def _install(monkeypatch, status):
    recorded = []
    monkeypatch.setattr(httpx, "Client", lambda **kw: _FakeClient(status, recorded))
    return recorded


def test_post_sends_bearer_and_user_agent(monkeypatch):
    rec = _install(monkeypatch, 200)
    assert discord.post(PAYLOAD, "tok", "chan") == "123"
    method, url, kw = rec[0]
    assert method == "POST"
    assert url == f"{discord.API}/channels/chan/messages"
    assert kw["headers"]["Authorization"] == "Bot tok"
    assert kw["headers"]["User-Agent"].startswith("DiscordBot (")


def test_edit_patches_existing_message(monkeypatch):
    rec = _install(monkeypatch, 200)
    assert discord.edit(PAYLOAD, "tok", "chan", "456") is True
    assert rec[0][0] == "PATCH"
    assert rec[0][1].endswith("/channels/chan/messages/456")


def test_edit_returns_false_when_message_gone(monkeypatch):
    for status in (400, 403, 404):
        _install(monkeypatch, status)
        assert discord.edit(PAYLOAD, "tok", "chan", "456") is False


def test_delete_returns_false_when_message_gone(monkeypatch):
    _install(monkeypatch, 404)
    assert discord.delete("tok", "chan", "456") is False
    _install(monkeypatch, 204)
    assert discord.delete("tok", "chan", "456") is True
