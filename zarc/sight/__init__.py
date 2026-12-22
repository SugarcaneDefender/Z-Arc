"""Her sight: the camera and pictures."""
import os

# OpenCV prints its own warnings straight into the console (e.g. "VIDEOIO(DSHOW): backend is generally
# available but can't be used to capture by index" every time the unplugged camera is retried). Z-Arc
# reports camera trouble itself (and OpenCV failures reach Python as exceptions), so OpenCV stays quiet. Must be
# set before cv2 loads.
os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")
os.environ.setdefault("OPENCV_VIDEOIO_DEBUG", "0")
