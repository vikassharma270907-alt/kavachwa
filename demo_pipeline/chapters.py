#!/usr/bin/env python3
"""Print YouTube chapter timestamps for FINAL_DEMO_VIDEO.mp4 (one per slide)."""

import make_captions as m


def main() -> int:
    blocks = m.slide_blocks(len(m.SCRIPT["slides"]))
    for slide, (start, _end) in zip(m.SCRIPT["slides"], blocks):
        t = 0 if slide["id"] == 1 else max(0.0, start - 0.6)
        print(f"{int(t // 60)}:{int(t % 60):02d} {slide['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
