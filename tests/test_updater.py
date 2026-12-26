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

if __name__ == "__main__":
    test_publish_and_detect(); print("ok")
