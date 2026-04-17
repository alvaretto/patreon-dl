from __future__ import annotations

import pytest

from patreon_dl.core.errors import InvalidURLError
from patreon_dl.core.urls import CampaignURL, PostURL, parse


class TestPostURLs:
    def test_plain_numeric_id(self) -> None:
        result = parse("https://www.patreon.com/posts/12345")
        assert isinstance(result, PostURL)
        assert result.post_id == "12345"
        assert result.slug is None
        assert result.kind == "post"

    def test_slug_with_id(self) -> None:
        result = parse("https://www.patreon.com/posts/my-awesome-video-67890")
        assert isinstance(result, PostURL)
        assert result.post_id == "67890"
        assert result.slug == "my-awesome-video"

    def test_trailing_slash(self) -> None:
        result = parse("https://www.patreon.com/posts/123/")
        assert isinstance(result, PostURL)
        assert result.post_id == "123"

    def test_query_string_ignored(self) -> None:
        result = parse("https://www.patreon.com/posts/999?utm_source=x")
        assert isinstance(result, PostURL)
        assert result.post_id == "999"

    def test_without_www(self) -> None:
        result = parse("https://patreon.com/posts/42")
        assert isinstance(result, PostURL)
        assert result.post_id == "42"

    def test_no_id_at_end_rejected(self) -> None:
        with pytest.raises(InvalidURLError, match="sin ID numérico"):
            parse("https://www.patreon.com/posts/only-slug-no-id")


class TestCampaignURLs:
    def test_creator_homepage(self) -> None:
        result = parse("https://www.patreon.com/myfavcreator")
        assert isinstance(result, CampaignURL)
        assert result.creator == "myfavcreator"
        assert result.kind == "campaign"

    def test_creator_with_posts_suffix(self) -> None:
        result = parse("https://www.patreon.com/myfavcreator/posts")
        assert isinstance(result, CampaignURL)
        assert result.creator == "myfavcreator"

    def test_new_c_format(self) -> None:
        result = parse("https://www.patreon.com/c/myfavcreator")
        assert isinstance(result, CampaignURL)
        assert result.creator == "myfavcreator"

    def test_uppercase_in_creator_preserved(self) -> None:
        result = parse("https://www.patreon.com/MyFavCreator")
        assert isinstance(result, CampaignURL)
        assert result.creator == "MyFavCreator"


class TestInvalidURLs:
    @pytest.mark.parametrize(
        "bad",
        [
            "",
            "   ",
            "not-a-url",
            "ftp://www.patreon.com/posts/1",
            "https://evil.example.com/posts/1",
            "https://youtube.com/watch?v=xyz",
            "https://www.patreon.com/",
            "https://www.patreon.com/login",
            "https://www.patreon.com/settings",
            "https://www.patreon.com/posts",  # missing id segment
            "https://www.patreon.com/bad chars",
        ],
    )
    def test_rejected(self, bad: str) -> None:
        with pytest.raises(InvalidURLError):
            parse(bad)

    def test_none_rejected(self) -> None:
        with pytest.raises(InvalidURLError):
            parse(None)  # type: ignore[arg-type]
