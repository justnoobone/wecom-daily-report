"""User-selected draft files. The default always follows the executable."""
import codecs
import json
import os
import tempfile
from pathlib import Path


def save_bytes(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        staging=Path(tmp.name)
        try:
            tmp.write(data)
            tmp.close()
            os.replace(staging,path)
        finally:
            tmp.close()
            staging.unlink(missing_ok=True)


class Draft:
    def __init__(self,default):
        self.default=default
        self.settings=default.with_name('文本设置.json')
        self.path=default
        self.encoding='utf-8'
        self.newline='\r\n'
        self.saved=''
        self.original=None

    def startup(self):
        if self.settings.is_file():
            custom=json.loads(self.settings.read_text(encoding='utf-8')).get('txt')
            if custom:
                self.select(Path(custom))
                return
        self.select(self.default)

    def select(self,path,remember=False):
        if not path.is_absolute() or path.suffix.lower()!='.txt':
            raise ValueError('请选择有效的 TXT 文件')
        if path==self.default and not path.exists():
            path.touch(exist_ok=True)
        data=path.read_bytes()
        if data.startswith((codecs.BOM_UTF16_BE,codecs.BOM_UTF16_LE)):
            encoding='utf-16'
        elif data.startswith(codecs.BOM_UTF8):
            encoding='utf-8-sig'
        else:
            encoding='utf-8'
        try:
            text=data.decode(encoding)
        except UnicodeDecodeError:
            if encoding!='utf-8':
                raise
            encoding='gb18030'
            text=data.decode(encoding)
        if '\x00' in text:
            raise ValueError('无法读取此 TXT，请先另存为 UTF-8 纯文本')
        if remember:
            setting={'txt':None if path==self.default else str(path)}
            save_bytes(self.settings,json.dumps(setting,ensure_ascii=False).encode('utf8'))
        self.path=path
        self.encoding=encoding
        self.newline='\r\n' if '\r\n' in text or not text else '\n'
        self.saved=text.replace('\r\n','\n').replace('\r','\n')
        self.original=data

    def changed_on_disk(self):
        return not self.path.is_file() or self.path.read_bytes()!=self.original

    def save(self,text):
        data=text.replace('\n',self.newline).encode(self.encoding)
        if data!=self.original or self.changed_on_disk():
            save_bytes(self.path,data)
        self.original=data
        self.saved=text
