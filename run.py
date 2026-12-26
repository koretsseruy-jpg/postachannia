"""Запуск програми «Постачання»: python run.py (або Postachannia.exe після збірки).

Діагностика без вікна: Postachannia.exe --recognize <файл обратки> <куди записати результат.json>
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _recognize_cli(src: str, dst: str) -> None:
    from obratky.ocr import find_tesseract
    from obratky.recognize import recognize_file
    r = recognize_file(src)
    d = r.to_dict()
    d["tesseract"] = find_tesseract()
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--recognize":
        _recognize_cli(sys.argv[2], sys.argv[3])
    else:
        from obratky.ui.app import main
        main()
