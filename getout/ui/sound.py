"""Retro sound effects, played with pygame-ce's mixer (see the Platform section).

If pygame-ce isn't installed or there is no audio device, the app stays silent
and keeps working; the title-bar button then shows NO SOUND.
"""

import os
from pathlib import Path

SOUNDS = Path(__file__).resolve().parent.parent / "assets" / "sounds"
NAMES = ("startup", "click", "alarm", "chime", "warning")


class Sound:
    def __init__(self):
        self.enabled = True
        self.available = False
        self._sounds = {}
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame
            pygame.mixer.pre_init(22050, -16, 1, 512)
            pygame.mixer.init()
            for name in NAMES:
                path = SOUNDS / f"{name}.wav"
                if path.exists():
                    self._sounds[name] = pygame.mixer.Sound(str(path))
            self.available = bool(self._sounds)
        except Exception:
            self.available = False

    def play(self, name):
        if self.enabled and self.available and name in self._sounds:
            try:
                self._sounds[name].play()
            except Exception:
                pass

    def stop(self):
        if self.available:
            try:
                import pygame
                pygame.mixer.stop()
            except Exception:
                pass

    def toggle(self):
        self.enabled = not self.enabled
        if not self.enabled:
            self.stop()
        return self.enabled
