from server.skipmarks import SkipMarkStore, series_key


def test_series_key_parses_episode_patterns():
    assert series_key("Show", "/films/Show.S01E02.1080p.WEB-DL.mkv") == "show|s1"
    assert series_key("Show", "/films/Show S02E10.mkv") == "show|s2"
    assert series_key("剧名", "/films/剧名 第2季第3集.mkv") == "剧名|s2"
    assert series_key("Show", "/films/Show EP12.mkv") == "show|s1"
    # Same series, later episode: same identity, marks are reused.
    assert series_key("Show", "/films/Show.S01E09.mkv") == \
        series_key("Show", "/films/Show.S01E02.mkv")
    # Different season: separate marks.
    assert series_key("Show", "/films/Show.S02E01.mkv") != \
        series_key("Show", "/films/Show.S01E01.mkv")


def test_series_key_falls_back_to_folder_and_stem():
    a = series_key("ep1", "/films/My Show/episode 1.mkv")
    b = series_key("ep2", "/films/My Show/episode 2.mkv")
    assert a == b  # same folder, similar stem
    assert series_key("Film", "/films/Film.2024.1080p.mkv") != a


def test_marks_save_reuse_and_delete(tmp_path):
    store = SkipMarkStore(tmp_path / "skipmarks.json")
    key = series_key("Show", "/films/Show.S01E02.mkv")
    assert store.get(key) is None
    store.set(key, 92.5, 2540.0)
    # A later episode of the same series sees the same marks.
    later = series_key("Show", "/films/Show.S01E07.mkv")
    assert store.get(later) == {"introEnd": 92.5, "outroStart": 2540.0}
    # Persisted across restarts, editable, deletable.
    store2 = SkipMarkStore(tmp_path / "skipmarks.json")
    assert store2.get(key)["introEnd"] == 92.5
    store2.set(key, 95.0, None)
    assert store2.get(key) == {"introEnd": 95.0}
    assert store2.delete(key)
    assert store2.get(key) is None
    assert not store2.delete(key)
