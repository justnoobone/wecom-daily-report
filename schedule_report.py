"""One-shot Windows tasks. Only this account's interactive desktop can run them."""
import sqlite3
import sys
import io
import hashlib
import random
import uuid
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timedelta
import win32com.client
import win32api
import win32security
import pywintypes

FROZEN = getattr(sys,'frozen',False)
ASSETS = Path(__file__).resolve().parent
ROOT = Path(sys.executable).resolve().parent if FROZEN else ASSETS
DATABASE = ROOT/'预约记录.db'
DRAFT = ROOT/'日报.txt'
PYTHONW = Path(sys.executable).with_name('pythonw.exe')
# Optional local default test group. It is never required and is not shipped.
# In a frozen onefile build ROOT is the exe directory, so a file placed next to
# the exe is found (ASSETS is only the temporary extraction directory).
TEST_GROUP = ROOT/'personal.npz'
TARGET = ROOT/'target.npz'
PERSON = ROOT/'contact.npz'
PREFIX = 'WeComReport_'
WAIT = '已预约'
RUN = '核对中'
CLICK = '待核实'
DONE = '已点击发送'
CANCEL = '已取消'
FAIL = '已停止'
EXPIRED = '已过期'


def next_evening(now):
    base=now.replace(hour=20,minute=0,second=0,microsecond=0)
    return base if base>now+timedelta(seconds=10) else base+timedelta(days=1)


def delay_limit(value,unit):
    value=value.strip() or '0'
    if not value.isdecimal() or unit not in ('分钟','秒'):
        raise ValueError('随机等待请填非负整数，填 0 关闭')
    seconds=int(value)*(60 if unit=='分钟' else 1)
    if seconds>86400:
        raise ValueError('随机等待不能超过 24 小时')
    return seconds


def draw_time(base,max_seconds):
    if base.tzinfo or base<datetime.now()+timedelta(seconds=10):
        raise ValueError('请填写至少 10 秒以后的本机时间')
    return base+timedelta(seconds=random.randint(0,max_seconds))


def target_label(ref):
    from wecom import kind_of, CONTACT
    name=str(ref['name'])
    return '联系人 · '+name if kind_of(ref)==CONTACT else name


@contextmanager
def database():
    conn=sqlite3.connect(DATABASE, timeout=8)
    conn.row_factory=sqlite3.Row
    try:
        with conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, due TEXT, target TEXT, digest TEXT, status TEXT,
                detail TEXT, profile BLOB, body TEXT, changed TEXT)''')
            yield conn
    finally:
        conn.close()


def stamp(t=None):
    return (t or datetime.now()).isoformat(timespec='seconds')


def mark(conn,uid,previous,status,detail=''):
    cur=conn.execute('''UPDATE jobs SET status=?, detail=?,changed=?,
        body=CASE WHEN ? IN (?,?) THEN body ELSE NULL END,
        profile=CASE WHEN ? IN (?,?) THEN profile ELSE NULL END
        WHERE id=? AND status=?''',
        (status,detail,stamp(),status,WAIT,RUN,status,WAIT,RUN,uid,previous))
    return cur.rowcount==1


def latest():
    with database() as conn:
        for row in conn.execute('SELECT id FROM jobs WHERE status=? AND changed<?',
                                (RUN,stamp(datetime.now()-timedelta(minutes=3)))).fetchall():
            mark(conn,row['id'],RUN,FAIL,'任务意外中止，请检查群聊和草稿')
        for row in conn.execute('SELECT id FROM jobs WHERE status=? AND due<?',
                                (WAIT,stamp(datetime.now()-timedelta(minutes=2)))).fetchall():
            mark(conn,row['id'],WAIT,EXPIRED,'超过预约时间两分钟，未补发')
        return conn.execute('SELECT id,due,target,status,detail FROM jobs ORDER BY rowid DESC LIMIT 15').fetchall()


def scheduler():
    service=win32com.client.Dispatch('Schedule.Service')
    service.Connect()
    return service


def task_command(uid,exe):
    exe_arg=' --wxwork-exe "'+str(exe)+'"'
    if FROZEN:
        return sys.executable, '--run '+uid+exe_arg
    return str(PYTHONW), '-X utf8 "'+str(ROOT/'schedule_report.py')+'" --run '+uid+exe_arg


def register(uid,due):
    from wecom import EXE as WXWORK_EXE
    service=scheduler()
    task=service.NewTask(0)
    task.RegistrationInfo.Description='企微日报 · 单次预约，仅在当前用户登录时执行'
    token=win32security.OpenProcessToken(win32api.GetCurrentProcess(),8)
    sid=win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token,1)[0])
    task.Principal.UserId=sid
    task.Principal.LogonType=3
    task.Principal.RunLevel=0
    settings=task.Settings
    settings.DisallowStartIfOnBatteries=False
    settings.StopIfGoingOnBatteries=False
    settings.StartWhenAvailable=False
    settings.ExecutionTimeLimit='PT2M'
    settings.DeleteExpiredTaskAfter='PT1M'
    settings.MultipleInstances=2
    trigger=task.Triggers.Create(1)
    trigger.StartBoundary=stamp(due)
    trigger.EndBoundary=stamp(due+timedelta(minutes=3))
    act=task.Actions.Create(0)
    act.Path,act.Arguments=task_command(uid,WXWORK_EXE)
    act.WorkingDirectory=str(ROOT)
    service.GetFolder('\\').RegisterTaskDefinition(PREFIX+uid,task,2,sid,None,3)


def remove_task(uid):
    try:
        scheduler().GetFolder('\\').DeleteTask(PREFIX+uid,0)
    except pywintypes.com_error:
        pass  # The job is already disarmed locally. Task Scheduler also expires the trigger.


def schedule(due,profile,text):
    text=text.replace('\r\n','\n').strip()
    if not text or len(text)>4000 or any(ord(c)<32 and c not in '\n\t' for c in text):
        raise ValueError('请输入 1 到 4000 个字符的纯文本日报')
    if due < datetime.now()+timedelta(seconds=10):
        raise ValueError('请预约至少 10 秒以后的时间')
    data=profile.read_bytes()
    from wecom import read_profile
    ref=read_profile(io.BytesIO(data))
    name=target_label(ref)
    if not str(ref['name']).strip() or not ref['title'].size or not ref['row'].size:
        raise ValueError('请重新绑定收件人')
    from wecom import templates
    templates()
    uid=uuid.uuid4().hex
    digest=hashlib.sha256(text.encode()).hexdigest()
    with database() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if conn.execute('SELECT 1 FROM jobs WHERE status IN (?,?)',(WAIT,RUN)).fetchone():
            raise ValueError('已有预约，请先取消或等它结束')
        if conn.execute('''SELECT 1 FROM jobs WHERE target=? AND digest=? AND substr(due,1,10)=?
                          AND status IN (?,?)''',(name,digest,due.date().isoformat(),CLICK,DONE)).fetchone():
            raise ValueError('当天已向该收件人提交过相同内容，请先核实聊天记录')
        conn.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)',
                     (uid,stamp(due),name,digest,WAIT,'已保存正文快照',data,text,stamp()))
    try:
        register(uid,due)
    except Exception as e:
        with database() as conn:
            mark(conn,uid,WAIT,FAIL,'注册任务失败 '+str(e))
        raise
    return uid


def cancel(uid):
    with database() as conn:
        if not mark(conn,uid,WAIT,CANCEL):
            raise ValueError('该预约已结束或正在执行，请查看企微')
    remove_task(uid)


def run(uid,wxwork_exe=None):
    if wxwork_exe:
        import wecom
        wecom.EXE=Path(wxwork_exe)
    with database() as conn:
        row=conn.execute('SELECT * FROM jobs WHERE id=? AND status=?',(uid,WAIT)).fetchone()
        if not row:
            return
        lag=(datetime.now()-datetime.fromisoformat(row['due'])).total_seconds()
        if lag < -1:
            return
        if lag>120:
            mark(conn,uid,WAIT,EXPIRED,'错过发送时间，未补发')
            return
        if not mark(conn,uid,WAIT,RUN,'正在检查收件人和输入框'):
            return
    def reserve_click():
        with database() as conn:
            if not mark(conn,uid,RUN,CLICK,'正在提交，如有异常请查看聊天记录，禁止自动重试'):
                raise RuntimeError('预约状态改变，停止发送')
    try:
        from wecom import read_profile,operate
        profile=read_profile(io.BytesIO(row['profile']))
        if target_label(profile)!=row['target'] or hashlib.sha256(row['body'].encode()).hexdigest()!=row['digest']:
            raise ValueError('预约快照损坏')
        activation=operate(str(profile['name']),profile,row['body'],reserve_click)
        with database() as conn:
            mark(conn,uid,CLICK,DONE,(activation or '已激活')+'，正文回读一致，已点击发送并确认输入框清空。请以聊天记录为准')
    except Exception as exc:
        detail=str(exc)[:240]+'。请检查企微，程序不会重试'
        with database() as conn:
            if not mark(conn,uid,RUN,FAIL,detail):
                mark(conn,uid,CLICK,CLICK,detail)
        return 1


def run_task(args):
    from argparse import ArgumentParser
    parser=ArgumentParser(description='执行一个已到点的企微日报预约')
    parser.add_argument('--run',required=True)
    parser.add_argument('--wxwork-exe')
    options=parser.parse_args(args)
    return run(options.run,options.wxwork_exe)


if __name__=='__main__' and len(sys.argv)>1 and sys.argv[1]=='--run':
    sys.exit(run_task(sys.argv[1:]))
