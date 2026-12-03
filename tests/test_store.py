"""WaypointStore: persistence, community CSV parsing, submit URL."""

import json

import pytest

import conftest


class Resp:
    def __init__(self, text):
        self._b = text.encode("utf-8")

    def read(self):
        return self._b


def fake_urlopen(monkeypatch, mod, text=None, exc=None, seen=None):
    def _open(req, timeout=None):
        if seen is not None:
            seen.append(req)
        if exc:
            raise exc
        return Resp(text)
    monkeypatch.setattr(mod, "urlopen", _open)


def test_add_persists_and_reloads_unicode(mod, data_dir):
    s = mod.WaypointStore()
    s.add("Café ★ 龍", 1.5, 2.5, -3.5)
    raw = (data_dir / "cd_waypoints.json").read_text(encoding="utf-8")
    assert "龍" in raw            # ensure_ascii=False
    s2 = mod.WaypointStore()
    s2.load()
    assert s2.local == [{"name": "Café ★ 龍", "absX": 1.5,
                         "absY": 2.5, "absZ": -3.5}]


def test_delete_rename_update_swap(mod):
    s = mod.WaypointStore()
    for i in range(3):
        s.add(f"w{i}", i, i, i)
    s.rename(1, "mid")
    s.update_coords(2, 9.0, 8.0, 7.0)
    s.swap(0, 2)
    assert [w["name"] for w in s.local] == ["w2", "mid", "w0"]
    assert s.local[0]["absX"] == 9.0
    s.delete(1)
    assert [w["name"] for w in s.local] == ["w2", "w0"]
    # out-of-range indexes are ignored
    s.delete(9)
    s.rename(-1, "x")
    s.swap(0, 5)
    s.update_coords(7, 1, 1, 1)
    assert [w["name"] for w in s.local] == ["w2", "w0"]
    s2 = mod.WaypointStore()
    s2.load()
    assert s2.local == s.local


def test_load_missing_file_is_empty(mod):
    s = mod.WaypointStore()
    s.load()
    assert s.local == []


CSV = ('Timestamp,Name,X,Y,Z\n'
       '2026-01-01,"Quoted Name",100.5,20,-300\n'
       '2026-01-01,Plain Name,1,2,3\n'
       '2026-01-01,"Bad coords",abc,2,3\n'
       'garbage line\n')


def test_fetch_shared_parses_rows_and_skips_bad(mod, monkeypatch):
    seen = []
    fake_urlopen(monkeypatch, mod, CSV, seen=seen)
    s = mod.WaypointStore()
    ok, msg = s.fetch_shared()
    assert ok and "Loaded 2" in msg
    assert [w["name"] for w in s.shared] == ["Quoted Name", "Plain Name"]
    assert s.shared[0]["absX"] == 100.5 and s.shared[0]["absZ"] == -300.0
    assert "_t=" in seen[0].full_url      # cache-bust


def test_fetch_shared_header_only_is_false(mod, monkeypatch):
    fake_urlopen(monkeypatch, mod, "Timestamp,Name,X,Y,Z\n")
    ok, msg = mod.WaypointStore().fetch_shared()
    assert not ok and "No waypoints" in msg


def test_fetch_shared_network_error_is_false(mod, monkeypatch):
    fake_urlopen(monkeypatch, mod, exc=OSError("down"))
    ok, msg = mod.WaypointStore().fetch_shared()
    assert not ok and "down" in msg


def test_submit_url_is_encoded(mod, monkeypatch):
    seen = []
    fake_urlopen(monkeypatch, mod, "", seen=seen)
    assert mod.WaypointStore().submit("a b&c=d", 1.0, 2.0, 3.0)
    url = seen[0]
    assert "a+b%26c%3Dd" in url and "&c=d" not in url
    assert "1.000000" in url
    fake_urlopen(monkeypatch, mod, exc=OSError("x"))
    assert mod.WaypointStore().submit("n", 1, 2, 3) is False


# Known bugs from the plan. xfail(strict): when the bug is fixed these flip
# to XPASS and fail loudly, so the marker gets removed on purpose.

def _old_versions_xfail(mod, request, reason):
    if mod.__name__ != "cdt23":
        request.applymarker(pytest.mark.xfail(
            strict=True, reason=reason + "; fixed in the v2.3 working copy"))


def test_corrupt_waypoint_file_is_not_overwritten(mod, data_dir, request):
    _old_versions_xfail(mod, request, "plan #8 / P3: corrupt file silently replaced")
    f = data_dir / "cd_waypoints.json"
    f.write_text('[{"name": "precious", "absX": 1', encoding="utf-8")
    s = mod.WaypointStore()
    s.load()
    s.add("new", 1, 2, 3)
    kept = [p for p in data_dir.iterdir()
            if "precious" in p.read_text(encoding="utf-8", errors="ignore")]
    assert kept          # the corrupt original must survive somewhere


@pytest.mark.parametrize("bad", ["nan", "inf", "1e30"])
def test_fetch_shared_rejects_non_finite_or_huge_coords(mod, monkeypatch,
                                                        bad, request):
    _old_versions_xfail(mod, request, "plan #9 / P3: community coords not validated")
    fake_urlopen(monkeypatch, mod,
                 f"h\nt,Evil,{bad},0,0\nt,Good,10,10,10\n")
    s = mod.WaypointStore()
    s.fetch_shared()
    assert [w["name"] for w in s.shared] == ["Good"]


# v2.3 only: guards added with the P3 fixes above.

def test_v23_unreadable_file_is_kept_and_reported(data_dir):
    mod = conftest.cdt23
    f = data_dir / "cd_waypoints.json"
    f.write_text('{"not": "a list"}', encoding="utf-8")
    s = mod.WaypointStore()
    s.load()
    assert s.local == [] and s.load_error
    backups = list(data_dir.glob("cd_waypoints.json.unreadable-*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == '{"not": "a list"}'
    assert str(backups[0]) in s.load_error


def test_v23_no_backup_means_no_save(data_dir, monkeypatch):
    mod = conftest.cdt23
    f = data_dir / "cd_waypoints.json"
    f.write_text('[{"name": "precious"', encoding="utf-8")

    def no_copy(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(mod.shutil, "copy2", no_copy)
    s = mod.WaypointStore()
    s.load()
    s.add("new", 1, 2, 3)
    assert f.read_text(encoding="utf-8") == '[{"name": "precious"'
    assert "disk full" in s.load_error


def test_v23_failed_save_leaves_the_old_list(data_dir, monkeypatch):
    mod = conftest.cdt23
    s = mod.WaypointStore()
    s.add("first", 1, 2, 3)
    f = data_dir / "cd_waypoints.json"
    before = f.read_text(encoding="utf-8")

    def crash(*_a, **_k):
        raise OSError("power cut")
    monkeypatch.setattr(mod.json, "dump", crash)
    with pytest.raises(OSError):
        s.add("second", 4, 5, 6)
    assert f.read_text(encoding="utf-8") == before
    assert [w["name"] for w in json.loads(before)] == ["first"]
    assert not (data_dir / "cd_waypoints.json.tmp").exists()


@pytest.mark.parametrize("v,ok", [
    (0.0, True), (-12127.1, True), (1_000_000.0, True), (-1_000_000.0, True),
    (1_000_000.1, False), (float("nan"), False), (float("inf"), False),
    (float("-inf"), False), ("12", False), (None, False),
])
def test_v23_coord_ok(v, ok):
    assert conftest.cdt23._coord_ok(v) is ok
