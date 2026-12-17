"""Bounded, in-memory capture delivery for the current North Star service."""
from collections import OrderedDict
import base64
import hashlib
import re
from threading import Lock


class Captures:
    def __init__(self, capacity=16*1024*1024):
        self.capacity=capacity
        self.size=0
        self.data=OrderedDict()
        self.lock=Lock()

    def get(self,digest):
        with self.lock:
            raw=self.data.get(digest)
            if raw is not None:
                self.data.move_to_end(digest)
            return raw

    def separate(self,info):
        # 'info' belongs to this response only. The authoritative SQLite snapshot stays intact.
        for row in [*info.get('revisions',[]),info.get('earlierPreview')]:
            if not row:continue
            for frame in (row,row.get('alternate')):
                if not frame:continue
                encoded=frame.pop('png',None)
                digest=frame.get('imageHash')
                if not isinstance(encoded,str) or len(encoded)>683000 or not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest):
                    continue
                try:
                    raw=base64.b64decode(encoded,validate=True)
                except ValueError:
                    continue
                if (len(raw)>min(512000,self.capacity) or not raw.startswith(b'\x89PNG\r\n\x1a\n')
                        or hashlib.sha256(raw).hexdigest()!=digest):
                    continue
                with self.lock:
                    if digest not in self.data:
                        self.data[digest]=raw
                        self.size+=len(raw)
                    self.data.move_to_end(digest)
                    while self.size>self.capacity:
                        self.size-=len(self.data.popitem(last=False)[1])
                frame['captureDigest']=digest
