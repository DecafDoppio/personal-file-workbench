from __future__ import annotations


class OpenCvCameraScanner:
    """One-shot camera QR adapter for Windows/Linux; OpenCV is an optional scan dependency."""

    def __init__(self, cv2_module=None):
        if cv2_module is None:
            try: import cv2 as cv2_module
            except ImportError as exc:
                raise RuntimeError(
                    "尚未安装摄像头扫码组件。请前往“设置与维护 → 功能组件”，"
                    "点击“管理打印/扫码组件…”安装“摄像头扫码”。"
                ) from exc
        self.cv2 = cv2_module

    def scan_once(self, camera_index: int = 0) -> str:
        capture = self.cv2.VideoCapture(camera_index)
        try:
            if not capture.isOpened(): raise RuntimeError("无法打开摄像头")
            detector = self.cv2.QRCodeDetector()
            for _ in range(120):
                ok, frame = capture.read()
                if not ok: continue
                value, _, _ = detector.detectAndDecode(frame)
                if value: return value
            raise RuntimeError("未识别到二维码")
        finally:
            capture.release()
