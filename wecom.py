import os
import sys
from pathlib import Path
import ctypes as ct
import time
import numpy as np
from PIL import ImageGrab
import cv2
import win32gui as gui
import win32api as api
import win32process as proc
import win32con as con

ct.windll.user32.SetProcessDPIAware()
ASSETS = Path(__file__).resolve().parent
EXE = Path(os.environ.get('WXWORK_EXE', r"C:\Program Files (x86)\WXWork\WXWork.exe"))
REQUIRED_UI = ('account','search','menu','category','tools','disabled','contact')


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def windows():
    hits = []
    def visit(hwnd, _):
        if not gui.IsWindowVisible(hwnd) or gui.GetClassName(hwnd) != 'WeWorkWindow' or gui.GetWindowText(hwnd) != '企业微信':
            return
        try:
            pid = proc.GetWindowThreadProcessId(hwnd)[1]
            handle = api.OpenProcess(0x1000, False, pid)
            buf = ct.create_unicode_buffer(2048)
            length = ct.c_ulong(len(buf))
            if ct.windll.kernel32.QueryFullProcessImageNameW(int(handle), 0, buf, ct.byref(length)):
                if Path(buf.value) == EXE:
                    hits.append(hwnd)
            handle.Close()
        except OSError:
            pass
    gui.EnumWindows(visit, None)
    return hits


def bounds(hwnd):
    w,h = gui.GetClientRect(hwnd)[2:]
    x,y = gui.ClientToScreen(hwnd,(0,0))
    return x,y,x+w,y+h


def grab(rect):
    return np.asarray(ImageGrab.grab(bbox=rect, all_screens=True).convert('RGB'))


def find(im, sample):
    check(all(a>=b for a,b in zip(im.shape,sample.shape)), '企微窗口过小')
    result = cv2.matchTemplate(im, sample, cv2.TM_CCOEFF_NORMED)
    _, score, _, pt = cv2.minMaxLoc(result)
    return pt,score



import subprocess
import win32clipboard as clip
from contextlib import contextmanager
from uuid import uuid4

UI = None


def ui_folders():
    if getattr(sys,'frozen',False):
        root=Path(sys.executable).resolve().parent
        return [root, ASSETS] if root != ASSETS else [root]
    return [ASSETS]


def load_ui(folder=None):
    """Load local screenshots of the user's own WeCom window.

    These templates are intentionally not shipped with the source because they
    contain account avatars, contact names and other local UI captures. A
    packaged exe looks next to itself first, then in bundled assets.
    """
    if folder is None:
        folders=ui_folders()
        folder=next((p for p in folders if all((p/name).is_file() for name in ('anchors.npz','sections.npz'))),folders[0])
    folder=Path(folder)
    ui={}
    for name in ('anchors.npz','sections.npz'):
        path=folder/name
        if not path.is_file():
            raise RuntimeError('缺少界面模板 '+name+'，请按 README 在本地准备并放到程序目录')
        try:
            with np.load(path) as f:
                ui.update(dict(f))
        except Exception as exc:
            raise RuntimeError('无法读取界面模板 '+name+'：'+str(exc)) from exc
    missing=[key for key in REQUIRED_UI if key not in ui]
    if missing:
        raise RuntimeError('界面模板缺少字段：'+', '.join(missing))
    wrong=[key for key in REQUIRED_UI if ui[key].ndim!=3 or ui[key].shape[2]!=3 or ui[key].dtype!=np.uint8]
    if wrong:
        raise RuntimeError('界面模板格式不正确（需要 uint8 RGB 图像）：'+', '.join(wrong))
    return ui


def templates():
    global UI
    if UI is None:
        UI = load_ui()
    return UI

GROUP='群聊'
CONTACT='联系人'


def kind_of(profile):
    kind=str(profile.get('kind',GROUP))
    check(kind in (GROUP,CONTACT),'无效的收件人类型')
    return kind


def candidates(panel):
    """Return only visible direct name matches in known sections, never chat history."""
    rows=[]
    if panel.shape[0]<90 or panel.shape[1]<380:
        return rows
    ui=templates()
    for kind,key in [(CONTACT,'contact'),(GROUP,'category')]:
        template=ui[key]
        (x,y),score=find(panel[:,:80],template)
        if score<.985 or abs(x-9)>2:
            continue
        top=y+37
        for offset in range(6):
            sy=top+64*offset
            if offset:
                # A one-pixel horizontal divider ends the section even when
                # another category immediately follows the last contact.
                divider=panel[sy-4:sy-1,20:370,0]
                if len(divider)<3:
                    break
                levels=np.median(divider,axis=1)
                if levels[1]>max(levels[0],levels[2])+7:
                    break
            row=panel[sy:sy+42,16:314]
            if row.shape[:2]!=(42,298) or row[2:40,2:38].std()<6:
                break
            # Only the name line counts. Group matches by member have a
            # highlighted second line and must not be mistaken for a person.
            red,green,blue=row[:,48:].transpose(2,0,1)
            ink=(red<68)&(green>75)&(green<165)&(blue>145)
            if ink[:26].sum()<6 or (kind==GROUP and ink[27:].sum()>ink[:26].sum()):
                continue
            rows.append(dict(kind=kind,row=row.copy(),y=sy))
    return rows


def same_result(candidate,profile):
    if kind_of(candidate)!=kind_of(profile):
        return False
    ref=profile['row']
    row=candidate['row'][:,:ref.shape[1]]
    if row.shape!=ref.shape:
        return False
    # Name and department must match independently of the avatar.
    return (match(row[2:40,2:38],ref[2:40,2:38],.98)
            and match(row[:,46:],ref[:,46:],.99))


def choose_result(rows,profile):
    hits=[r for r in rows if same_result(r,profile)] if profile is not None else rows
    check(len(hits)==1,'没有唯一匹配的收件人，请检查姓名、头像、部门或群人数，并重新绑定')
    return hits[0]


def read_profile(file):
    with np.load(file) as data:
        return dict(data)


def match(im, template, threshold=.98):
    if im.shape != template.shape:
        return False
    return find(im,template)[1] >= threshold


@contextmanager
def opened():
    for _ in range(20):
        try:
            clip.OpenClipboard()
            break
        except Exception:
            time.sleep(.025)
    else:
        raise RuntimeError('剪贴板被占用')
    try:
        yield
    finally:
        clip.CloseClipboard()


class Clipboard:
    def __enter__(self):
        self.saved = {}
        with opened():
            for fmt in [clip.CF_UNICODETEXT,clip.CF_HDROP,clip.CF_DIB,
                        clip.RegisterClipboardFormat('HTML Format'),
                        clip.RegisterClipboardFormat('Rich Text Format'),
                        clip.RegisterClipboardFormat('PNG')]:
                if clip.IsClipboardFormatAvailable(fmt):
                    self.saved[fmt] = clip.GetGlobalMemory(clip.GetClipboardDataHandle(fmt))
            check(self.saved or not clip.CountClipboardFormats(), '剪贴板格式特殊，请先复制一段普通文字')
        self.seq = clip.GetClipboardSequenceNumber()
        return self

    def put(self, value):
        with opened():
            check(self.seq == clip.GetClipboardSequenceNumber(), '剪贴板已变动')
            clip.EmptyClipboard()
            clip.SetClipboardText(value.replace('\n','\r\n'),clip.CF_UNICODETEXT)
        self.seq = clip.GetClipboardSequenceNumber()

    def copied(self, expected):
        time.sleep(.17)
        with opened():
            check(self.seq != clip.GetClipboardSequenceNumber() and clip.IsClipboardFormatAvailable(13),
                  '无法回读输入框，请人工核对')
            value = clip.GetClipboardData(13).replace('\r\n','\n')
            check(value == expected, '回读的输入内容不一致，请人工核对草稿')
        self.seq = clip.GetClipboardSequenceNumber()

    def __exit__(self,*exc):
        if self.seq == clip.GetClipboardSequenceNumber():
            with opened():
                clip.EmptyClipboard()
                for fmt, data in self.saved.items():
                    clip.SetClipboardData(fmt,data)


def activate(hwnd):
    """Ask Windows for focus, then use the verified title bar if focus was denied."""
    def active():
        return gui.GetForegroundWindow()==hwnd and not gui.IsIconic(hwnd)

    if active():
        return '已在前台'
    if gui.IsIconic(hwnd):
        gui.ShowWindow(hwnd,con.SW_RESTORE)
        time.sleep(.35)
    if not active():
        ct.windll.user32.SetForegroundWindow(hwnd)
    for _ in range(8):
        if active():
            return '窗口恢复'
        time.sleep(.08)

    # A timer started by Task Scheduler often has no foreground activation rights.
    # Windows may put an ordinary raised window behind the active application.
    flags=con.SWP_NOSIZE|con.SWP_NOMOVE|con.SWP_NOACTIVATE|con.SWP_NOOWNERZORDER
    gui.SetWindowPos(hwnd,con.HWND_TOP,0,0,0,0,flags)
    time.sleep(.32)
    if active():
        return '窗口置前'
    check(gui.IsWindowEnabled(hwnd) and not gui.IsIconic(hwnd),'企微有弹窗或无法还原')
    x,y,right,bottom=bounds(hwnd)
    pt=((x+right)//2,y+10)
    if gui.WindowFromPoint(pt)!=hwnd and not gui.GetWindowLong(hwnd,con.GWL_EXSTYLE)&con.WS_EX_TOPMOST:
        try:
            gui.SetWindowPos(hwnd,con.HWND_TOPMOST,0,0,0,0,flags)
            time.sleep(.18)
        finally:
            gui.SetWindowPos(hwnd,con.HWND_NOTOPMOST,0,0,0,0,flags)
        time.sleep(.15)
    check(right-x>680 and bottom-y>400 and gui.WindowFromPoint(pt)==hwnd,
          '企微标题栏仍被遮挡，请关闭置顶窗口')
    ui=templates()
    top=grab((x,y,right,y+85))
    check(find(top[:,:175],ui['account'])[1]>.985 and find(top[:,:290],ui['search'])[1]>.97,
          '无法核对账号和搜索框，请检查登录、弹窗和消息页')
    old=api.GetCursorPos()
    check(not any(api.GetAsyncKeyState(k)&0x8000 for k in (1,2,16,17,18,27,91,92)),
          '正在使用鼠标或键盘，未切换窗口')
    try:
        api.SetCursorPos(pt)
        check(gui.WindowFromPoint(pt)==hwnd and api.GetCursorPos()==pt and bounds(hwnd)==(x,y,right,bottom),
              '窗口或鼠标已移动')
        api.mouse_event(con.MOUSEEVENTF_LEFTDOWN,0,0)
        api.mouse_event(con.MOUSEEVENTF_LEFTUP,0,0)
    finally:
        if api.GetCursorPos()==pt:
            api.SetCursorPos(old)
    for _ in range(12):
        if active():
            return '点击已核对的企微标题栏'
        time.sleep(.08)
    raise RuntimeError('企微未切到前台，未输入内容')


def wake():
    desktop = ct.windll.user32
    desktop.OpenInputDesktop.restype = ct.c_void_p
    h = desktop.OpenInputDesktop(0,False,0x100)
    check(h,'桌面已锁定或不可用')
    desktop.CloseDesktop(ct.c_void_p(h))
    hits = windows()
    if not hits:
        subprocess.Popen([str(EXE)],cwd=EXE.parent)
        for _ in range(32):
            time.sleep(.5)
            hits = windows()
            if hits:
                break
    check(len(hits)==1,'找不到唯一的企业微信主窗口，请先登录并打开消息页')
    hwnd = hits[0]
    method=activate(hwnd)
    time.sleep(.45)
    check(gui.GetForegroundWindow()==hwnd,'未能将企微切到前台')
    return hwnd,method


class FocusChanged(RuntimeError):
    pass


def wait_idle():
    deadline=time.monotonic()+25
    while ((api.GetTickCount()-api.GetLastInputInfo()) & 0xffffffff)<1800:
        check(time.monotonic()<deadline,'键鼠持续操作超过 25 秒，请在空闲时段预约')
        time.sleep(.25)


class Chat:
    def __init__(self, *, browsing=False):
        self.browsing=browsing
        self.stage='唤起企微'
        self.started_input=False
        self.hwnd,self.activation = wake()
        self.rect = bounds(self.hwnd)
        self.cursor = api.GetCursorPos()
        self.restore_at = self.cursor
        self.origin = self.rect[:2]
        self.screen = self.frame()
        (x,y),score = find(self.screen[:120,:180], templates()['account'])
        check(score>.985,'企微账号、缩放或界面不匹配')
        self.dx,self.dy = x-14,y-22
        check(self.is_home(self.screen),'请先关闭企微搜索框并切回消息页')

    def check_window(self):
        if gui.GetForegroundWindow()!=self.hwnd or bounds(self.hwnd)!=self.rect:
            raise FocusChanged(self.stage+'时企微失去焦点或窗口移动')
        check(not any(api.GetAsyncKeyState(k)&0x8000 for k in (1,2,16,17,18,27,91,92)),
              '检测到按键，已停止')

    def guard(self, *, exact=False):
        self.check_window()
        current=api.GetCursorPos()
        if current==self.cursor:
            return
        # Only a read-only search/preview can tolerate drift. Never change
        # the target of a pending click or relax scheduled-send checks.
        check(self.browsing and not self.started_input and not exact,
              '点击或发送时鼠标位置变化，已停止')
        start=stable=time.monotonic()
        while True:
            time.sleep(.04)
            self.check_window()
            point=api.GetCursorPos()
            now=time.monotonic()
            if max(abs(point[i]-current[i]) for i in (0,1))>4:
                current=point
                stable=now
            if now-stable>=.24:
                self.restore_at=point
                # Keep the pointer away from result rows and toolbar tooltips.
                self.cursor=((self.rect[0]+self.rect[2])//2,self.rect[1]+10)
                api.SetCursorPos(self.cursor)
                time.sleep(.06)
                self.check_window()
                return
            check(now-start<5,'鼠标连续移动超过 5 秒，已暂停本次检查，请停稳后重试')

    def restore_cursor(self):
        if api.GetCursorPos()==self.cursor:
            api.SetCursorPos(self.restore_at)

    def frame(self):
        self.guard()
        return grab(self.rect)

    def crop(self,a,x,y,w,h):
        x+=self.dx
        y+=self.dy
        return a[y:y+h,x:x+w]

    def same(self,a,key,x,y):
        ui=templates()
        h,w = ui[key].shape[:2]
        return match(self.crop(a,x,y,w,h), ui[key])

    def is_home(self,a):
        return self.same(a,'account',14,22) and self.same(a,'search',82,25)

    def key(self,k,ctrl=False):
        self.guard()
        keys = ([17] if ctrl else []) + [k]
        for code in keys:
            api.keybd_event(code,0,0,0)
        for code in reversed(keys):
            api.keybd_event(code,0,con.KEYEVENTF_KEYUP,0)
        time.sleep(.09)

    def click(self,x,y,search=False):
        self.guard()
        pt = (x+self.origin[0],y+self.origin[1])
        def verify():
            hit = gui.WindowFromPoint(pt)
            if search:
                check(hit and gui.GetClassName(hit)=='SearchResultWindow2' and
                      gui.GetAncestor(hit,3)==self.hwnd and
                      proc.GetWindowThreadProcessId(hit)==proc.GetWindowThreadProcessId(self.hwnd),
                      '搜索窗口不属于当前企微')
                return
            check(hit and (hit == self.hwnd or gui.IsChild(self.hwnd,hit)),
                  '目标被其他窗口遮挡')
        verify()
        api.SetCursorPos(pt)
        self.cursor=pt
        self.guard(exact=True)
        verify()
        check(api.GetCursorPos()==pt,'点击位置改变，已取消点击')
        api.mouse_event(con.MOUSEEVENTF_LEFTDOWN,0,0)
        api.mouse_event(con.MOUSEEVENTF_LEFTUP,0,0)

    def results(self):
        self.guard()
        x,y=self.origin
        hwnd=gui.WindowFromPoint((x+self.dx+114,y+self.dy+122))
        check(hwnd and gui.GetClassName(hwnd)=='SearchResultWindow2' and
              gui.GetAncestor(hwnd,3)==self.hwnd and
              proc.GetWindowThreadProcessId(hwnd)==proc.GetWindowThreadProcessId(self.hwnd),
              '企微未显示搜索结果，请检查名称或网络')
        box=bounds(hwnd)
        left,top=box[:2]
        check(abs(left-x-self.dx-76)<=2 and abs(top-y-self.dy-54)<=2,
              '企微搜索结果面板位置变化')
        return candidates(grab(box)),left-x,top-y

    def lookup(self,cb,name):
        self.stage='搜索收件人'
        # Keep hover effects and tooltips away from the result, toolbar and input.
        self.guard()
        self.cursor=(self.origin[0]+(self.rect[2]-self.origin[0])//2,self.origin[1]+10)
        api.SetCursorPos(self.cursor)
        self.key(ord('F'),True)
        time.sleep(.22)
        check(self.same(self.frame(),'menu',85,61),'没有识别到企微搜索菜单')
        cb.put(name)
        self.key(ord('V'),True)
        time.sleep(.85)
        return self.results()

    def search(self,cb,name,profile):
        rows,_,_=self.lookup(cb,name)
        chosen=choose_result(rows,profile)
        time.sleep(.22)
        rows,left,top=self.results()
        result=choose_result(rows,profile if profile is not None else chosen)
        check(result['y']==chosen['y'] and match(result['row'],chosen['row'],.998),'搜索结果有变动')
        row=result['row']
        self.stage='打开会话'
        self.click(left+38,top+result['y']+21,search=True)
        self.guard()
        self.cursor=(self.origin[0]+(self.rect[2]-self.origin[0])//2,self.origin[1]+10)
        api.SetCursorPos(self.cursor)
        time.sleep(.65)
        a = self.frame()
        check(self.is_home(a),'会话未打开')
        (x,y), score=find(a[len(a)//2:],templates()['tools'])
        y+=len(a)//2
        check(score>.985,'没有识别到输入工具栏')
        self.tx,self.ty=x,y
        self.title_x=x-13
        bound=profile is not None and 'title' in profile
        width=profile['title'].shape[1] if bound else min(480,a.shape[1]-self.title_x-160)
        title=a[self.dy+21:self.dy+54,self.title_x:self.title_x+width]
        check(width>50 and title.std()>8,'未找到聊天标题')
        self.ref = profile if bound else dict(name=name,kind=result['kind'],title=title.copy(),row=row.copy())
        self.verify(a)
        return self.ref

    def verify(self,a):
        title=self.ref['title']
        start=self.dy+21
        current=a[start:start+33,self.title_x:self.title_x+title.shape[1]]
        check(self.is_home(a) and match(current,title,.995),'聊天标题或账号不一致')
        check(match(a[self.ty:self.ty+28,self.tx:self.tx+196],templates()['tools']),
              '输入区位置发生变化')

    def empty(self,a):
        self.verify(a)
        (x,y),score=find(a[-95:,self.tx+200:],templates()['disabled'])
        check(score>.985,'输入框可能已有草稿，未继续操作')
        x+=self.tx+200
        y+=len(a)-95
        body=a[self.ty+33:y,self.tx+2:x+48]
        check(body.size and np.count_nonzero(np.abs(body.astype(int)-[44,44,45]).max(axis=2)>12)<=22,
              '输入区非空或被遮挡')
        return x,y

    def prepare(self,cb,text):
        self.stage='检查输入框'
        self.click(self.tx+80,self.ty+48)
        time.sleep(.2)
        x,y=self.empty(self.frame())
        self.stage='输入正文'
        self.started_input=True
        cb.put(text)
        check(cb.seq==clip.GetClipboardSequenceNumber(),'剪贴板内容已变化')
        self.key(ord('V'),True)
        time.sleep(.35)
        a=self.frame()
        self.verify(a)
        region=a[y:y+26,x:x+52]
        check(region.max()>125 and np.count_nonzero(region.max(axis=2)>100)>35,'发送按钮未激活，请检查草稿或安全验证提示')
        cb.put(str(uuid4()))
        self.key(ord('A'),True)
        self.key(ord('C'),True)
        cb.copied(text)
        self.key(con.VK_RIGHT)
        a=self.frame()
        self.verify(a)
        check(match(a[y:y+26,x:x+52],region,.98),'发送按钮状态有变动')
        return x,y

    def submit(self,x,y):
        self.stage='核对发送结果'
        self.verify(self.frame())
        self.click(x+24,y+13)
        time.sleep(.6)
        if api.GetCursorPos()==self.cursor:
            api.SetCursorPos((self.origin[0]+self.tx+70,self.origin[1]+self.ty+50))
            self.cursor=api.GetCursorPos()
        time.sleep(.2)
        self.empty(self.frame())


def search_recipients(name):
    check(name.strip() and not any(ord(c)<32 for c in name),'请填写姓名或群名')
    chat=Chat(browsing=True)
    try:
        with Clipboard() as cb:
            rows,_,_=chat.lookup(cb,name)
            time.sleep(.25)
            rows,_,_=chat.results()
            chat.key(con.VK_ESCAPE)
            check(rows,'没有找到联系人或群聊，请输入完整姓名或群名')
            return [dict(name=name,kind=r['kind'],row=r['row']) for r in rows]
    finally:
        chat.restore_cursor()


def operate(name,profile=None,text=None,before_send=None):
    check(text is None or (profile is not None and 'title' in profile and before_send is not None),
          '发送前必须先核对并绑定收件人')
    check(profile is None or str(profile['name'])==name,'收件人与绑定信息不一致')
    for attempt in range(2):
        if text is not None or attempt:
            wait_idle()
        chat=None
        try:
            chat=Chat(browsing=text is None)
            return interact(chat,name,profile,text,before_send)
        except FocusChanged:
            # No recovery past the first possible body input. Never replay a click.
            if attempt or profile is None or (chat is not None and chat.started_input):
                raise
            time.sleep(1.2)


def interact(chat,name,profile,text,before_send):
    try:
        with Clipboard() as cb:
            info=chat.search(cb,name,profile)
            if profile is None or "title" not in profile:
                return info
            chat.empty(chat.frame())
            if text is not None:
                check(before_send is not None and text.strip(),'缺少发送参数')
                x,y=chat.prepare(cb,text)
                before_send()
                chat.submit(x,y)
                return chat.activation
    finally:
        chat.restore_cursor()
