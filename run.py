#!/usr/bin/env python3
"""快递追踪系统 — 主入口"""
import sys
from pathlib import Path

# 确保项目根目录在 path 中
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tracker.cli import main

if __name__ == "__main__":
    main()
