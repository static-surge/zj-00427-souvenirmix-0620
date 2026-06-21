#!/usr/bin/env python3
"""景区套餐组合工具入口脚本"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scenic_package.cli import main

if __name__ == "__main__":
    sys.exit(main())
