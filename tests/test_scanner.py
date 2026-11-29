import pytest

from personal_file_manager.print_plugin.scanner import OpenCvCameraScanner


class Capture:
    def __init__(self, opened=True): self.opened = opened; self.released = False
    def isOpened(self): return self.opened
    def read(self): return True, object()
    def release(self): self.released = True


class Detector:
    def __init__(self, value): self.value = value
    def detectAndDecode(self, frame): return self.value, None, None


class FakeCv2:
    def __init__(self, value="PFW1:" + "a" * 32 + ":1", opened=True):
        self.capture = Capture(opened); self.value = value
    def VideoCapture(self, index): return self.capture
    def QRCodeDetector(self): return Detector(self.value)


def test_camera_scan_and_release():
    cv2 = FakeCv2(); assert OpenCvCameraScanner(cv2).scan_once() == cv2.value
    assert cv2.capture.released


def test_camera_open_failure_still_releases():
    cv2 = FakeCv2(opened=False)
    with pytest.raises(RuntimeError): OpenCvCameraScanner(cv2).scan_once()
    assert cv2.capture.released
