"""Simple import test using the hybrid test layout."""
import sys

sys.path.insert(0, "src")

# Test that all core modules import correctly
from prim.cli import app

print("All imports successful!")
print(f"Top-level app: {type(app).__name__}")
