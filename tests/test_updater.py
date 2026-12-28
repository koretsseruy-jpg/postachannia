import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obratky import updater, __version__

def test_publish_and_detect():
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "Postachannia-Setup-9.1.2.exe")
        open(src, "wb").write(b"x")
        upd = os.path.join(d, "_оновлення")
        assert updater.publish(src, upd, "нове") == "9.1.2"
        a = updater.available(upd)
        assert a and a["version"] == "9.1.2" and os.path.isfile(a["file"])
        json.dump({"version": __version__, "file": "Postachannia-Setup-9.1.2.exe"}, open(os.path.join(upd, "version.json"), "w"))
        assert updater.available(upd) is None
        assert updater.available(os.path.join(d, "nope")) is None
    assert updater.newer("0.10.0", "0.9.9") and not updater.newer("0.5.0", "0.5.0")



def test_github_release():
    import io, urllib.request
    rel = {"tag_name": "v99.0.0", "body": "нове", "assets": [
        {"name": "Postachannia-Setup-99.0.0.exe", "browser_download_url": "https://example.invalid/s.exe"}]}

    class R(io.BytesIO):
        headers = {"Content-Length": "3"}
        def __enter__(self): return self
        def __exit__(self, *a): pass
    orig = urllib.request.urlopen
    urllib.request.urlopen = lambda req, timeout=0: R(json.dumps(rel).encode() if "api.github" in req.full_url else b"exe")
    try:
        f = updater.from_github()
        assert f and f["version"] == "99.0.0" and f["url"].endswith("s.exe")
        with tempfile.TemporaryDirectory() as d:
            assert updater.find(d)["version"] == "99.0.0"
        p = updater.download(f)
        assert open(p, "rb").read() == b"exe"
        rel["tag_name"] = "v0.0.1"
        assert updater.from_github() is None
    finally:
        urllib.request.urlopen = orig

if __name__ == "__main__":
    test_publish_and_detect(); test_github_release(); print("ok")
