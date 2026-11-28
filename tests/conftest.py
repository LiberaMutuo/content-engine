"""Settings for the whole test run."""
import os

# Clips in the tests are encoded with the fastest x264 preset: the look is checked on pixels, not on quality.
os.environ.setdefault("CONTENT_ENGINE_X264_PRESET", "ultrafast")
