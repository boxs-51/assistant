import os
import json
import base64
import threading
import mimetypes
import logging

logger = logging.getLogger(__name__)

class FileEncoder:
    def __init__(self, eval_js_cb):
        self._eval_js = eval_js_cb

    def encode_async(self, file_paths: list, request_ids=None, auth_generation=None, emit_js=None):
        if not file_paths: return
        for path in file_paths:
            threading.Thread(target=self._worker, args=(path, (request_ids or {}).get(path), auth_generation, emit_js), daemon=True).start()

    def _worker(self, path: str, request_id=None, auth_generation=None, emit_js=None):
        def emit(name, payload):
            if request_id is not None:
                payload.update(request_id=request_id, auth_generation=auth_generation)
            (emit_js or self._eval_js)("window." + name + " && window." + name + "("
                          + json.dumps(payload, ensure_ascii=False) + ")")
        try:
            size = os.path.getsize(path)
            mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
            raw_bytes = bytearray()
            
            with open(path, "rb") as f:
                while chunk := f.read(1024 * 1024):
                    raw_bytes.extend(chunk)
                    emit("onFileEncodeProgress", {"path": path, "progress": int((len(raw_bytes)/size)*100) if size else 100})
            
            payload = {
                "path": path, "filename": os.path.basename(path), "mime_type": mime,
                "b64_data": base64.b64encode(raw_bytes).decode("utf-8"),
                "size": size
            }
            emit("onFileEncodeComplete", payload)
        except Exception as e:
            emit("onFileEncodeError", {"path": path, "error": str(e)})