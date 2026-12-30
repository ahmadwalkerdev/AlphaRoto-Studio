"""Titik masuk AlphaRoto Studio (GUI).

Argumen:
  --player [file.mov]   langsung buka Alpha MOV Player
"""
import sys

if __name__ == "__main__":
    if "--player" in sys.argv[1:]:
        from alpha_roto.ui.alpha_player_window import run_player

        sys.exit(run_player([sys.argv[0]] + [a for a in sys.argv[1:] if a != "--player"]))
    from alpha_roto.ui.main_window import run

    sys.exit(run())
