from __future__ import annotations

import pytest

from patreon_dl.core.name_template import DEFAULT_TEMPLATE, render, sanitize_component


class TestSanitizeComponent:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Plain", "Plain"),
            ("a/b", "a_b"),
            ("a\\b", "a_b"),
            ("a:b", "a_b"),
            ('with"quote', "with_quote"),
            ("pipe|this", "pipe_this"),
            ("wild*card?here", "wild_card_here"),
            ("ctrl\x00char", "ctrl_char"),
            ("  leading/trailing . ", "leading_trailing"),
            ("multi___under", "multi_under"),
            ("", "_"),
            ("...", "_"),
        ],
    )
    def test_basic_cases(self, raw: str, expected: str) -> None:
        assert sanitize_component(raw) == expected

    def test_windows_reserved_prefixed(self) -> None:
        assert sanitize_component("CON") == "_CON"
        assert sanitize_component("com1") == "_com1"

    def test_unicode_nfkc(self) -> None:
        # fullwidth 'A' (U+FF21) → 'A'
        assert sanitize_component("\uff21BC") == "ABC"

    def test_truncation(self) -> None:
        long = "x" * 500
        result = sanitize_component(long, max_len=50)
        assert len(result) == 50


class TestRender:
    def test_default_template(self) -> None:
        path = render(
            DEFAULT_TEMPLATE,
            {
                "uploader": "Cool Creator",
                "upload_date": "20260417",
                "title": "Episode 1",
                "id": "98765",
                "ext": "mp4",
            },
        )
        assert path.parts == ("Cool Creator", "20260417 - Episode 1 [98765].mp4")

    def test_missing_keys_replaced_with_underscore(self) -> None:
        path = render(
            "%(uploader)s/%(title)s.%(ext)s",
            {"uploader": "A", "title": "B"},  # missing ext
        )
        assert path.parts == ("A", "B._")

    def test_values_are_sanitized(self) -> None:
        path = render(
            "%(uploader)s/%(title)s.mp4",
            {"uploader": "evil/creator", "title": "has:colons"},
        )
        # evil/creator queda como evil_creator (no se rompe la estructura)
        assert path.parts == ("evil_creator", "has_colons.mp4")

    def test_forbidden_chars_in_template_become_path_separators_only_via_slash(self) -> None:
        # El slash en el template SÍ es separador — no debe sanitizarse
        path = render("a/b/c.txt", {})
        assert path.parts == ("a", "b", "c.txt")

    def test_empty_template_gives_underscore(self) -> None:
        path = render("", {})
        assert str(path) == "_"
