"""Presigned URLs are made for the public address and work there (G27)."""

from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.config import get_settings
from app.services import storage


@pytest.fixture
def public_endpoint(monkeypatch):
    def _set(url: str) -> None:
        monkeypatch.setattr(get_settings(), "s3_public_endpoint_url", url)
        storage._signer.cache_clear()

    yield _set
    storage._signer.cache_clear()


@pytest.mark.parametrize("make", [storage.presigned_upload_url, storage.presigned_download_url])
def test_urls_use_the_public_host_and_sign_it(public_endpoint, make):
    public_endpoint("https://hq.example.com:9443")
    url = urlsplit(make("log_bundle/d/1"))
    assert (url.scheme, url.netloc) == ("https", "hq.example.com:9443")
    assert url.path == f"/{get_settings().s3_bucket}/log_bundle/d/1"
    query = parse_qs(url.query)
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert "host" in query["X-Amz-SignedHeaders"][0].split(";")


async def test_upload_and_download_against_real_storage(public_endpoint):
    public_endpoint(get_settings().s3_endpoint_url)
    key = storage.object_key("log_bundle", "test", str(storage.new_object_id()))
    async with httpx.AsyncClient() as client:
        put = await client.put(storage.presigned_upload_url(key), content=b"hello")
        assert put.status_code == 200, put.text
        got = await client.get(storage.presigned_download_url(key))
        assert got.content == b"hello"
        # Signed for another host: refused, so the host really is covered.
        endpoint = get_settings().s3_endpoint_url
        public_endpoint("http://storage.invalid:9000")
        moved = storage.presigned_download_url(key).replace("http://storage.invalid:9000", endpoint)
        assert (await client.get(moved)).status_code == 403
