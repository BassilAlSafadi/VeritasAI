"""The .env file that holds the keys."""

from fake_news_detector.config import Settings, load_env_file


def test_env_file_fills_missing_variables_only(tmp_path, monkeypatch):
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "VERITAS_MODEL", "VERITAS_FALLBACK_MODELS"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("VERITAS_MAX_SEARCH_ROUNDS", "2")
    path = tmp_path / ".env"
    path.write_text(
        '# comment\nGEMINI_API_KEY="abc=123"\nGROQ_API_KEY=paste-your-groq-key-here\nVERITAS_MAX_SEARCH_ROUNDS=9\n'
        "VERITAS_FALLBACK_MODELS=gemini-3.6-flash, gpt-oss-120b\n",
        encoding="utf-8-sig",
    )
    load_env_file(path)
    settings = Settings.from_env()

    assert settings.gemini_api_key == "abc=123"
    assert settings.groq_api_key == "", "an unfilled placeholder is not a key"
    assert settings.max_search_rounds == 2, "the shell wins over the file"
    assert settings.fallback_models == ("gemini-3.6-flash", "gpt-oss-120b")
    assert "abc=123" not in repr(settings)
