"""Fayl ruxsatlari: maxfiy ma'lumotli fayllarni kompyuterdagi boshqa foydalanuvchilar o'qiy olmasin (fayl 0600, papka 0700)."""
import os


def make_private(path, create=False):
    """Eng yaxshi urinish: ruxsatni o'zgartirib bo'lmasa (boshqa egasi, FAT/tarmoq diski, Windows) ish to'xtamaydi."""
    try:
        if create and not os.path.exists(path):
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        os.chmod(path, 0o700 if os.path.isdir(path) else 0o600)
    except OSError:
        pass
