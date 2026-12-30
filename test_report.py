import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
import schedule_report as jobs
import wecom
from drafts import Draft
from wecom import operate as real_operate


def fixtures(folder):
    """Build synthetic profiles and UI pieces; no real screenshots are needed."""
    yy,xx=np.mgrid[0:38,0:36]
    avatar=np.stack([
        (140+xx*2+yy)%248,
        (110+xx+yy)%220,
        (70+xx+yy)%140,
    ],axis=-1).astype(np.uint8)
    row=np.full((42,208,3),44,dtype=np.uint8)
    row[2:40,2:38]=avatar
    row[8:24,64:72]=[45,140,242]
    row[10:22,84:92]=[45,140,242]
    def pattern(h,w,seed):
        yy,xx=np.mgrid[0:h,0:w]
        return np.stack([
            (xx*5+yy*3+seed*19)%210+20,
            (xx*7+yy*5+seed*31)%210+20,
            (xx*3+yy*11+seed*43)%210+20,
        ],axis=-1).astype(np.uint8)
    profile=dict(name='测试群',kind=wecom.GROUP,title=pattern(33,97,2),row=row)
    path=folder/'test_group.npz'
    np.savez_compressed(path,**profile)
    ui={
        'account':pattern(31,31,3),
        'search':pattern(26,69,4),
        'tools':pattern(28,196,5),
        'disabled':pattern(26,52,6),
        'contact':pattern(23,52,7),
        'category':pattern(23,40,8),
    }
    return path,ui


class Tests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=jobs.ROOT)
        self.addCleanup(temp.cleanup)
        def replace(obj,key,*args,**kw):
            p=patch.object(obj,key,*args,**kw)
            self.addCleanup(p.stop)
            return p.start()
        self.temp=Path(temp.name)
        replace(jobs,'DATABASE',self.temp/'db')
        profile,ui=fixtures(self.temp)
        replace(jobs,'TEST_GROUP',profile)
        replace(wecom,'UI',ui)
        self.register=replace(jobs,'register')
        replace(jobs,'remove_task')
        self.client=replace(wecom,'operate')
        self.due=datetime.now()+timedelta(minutes=5)

    def book(self,path=None,body='第一行\n第二行'):
        return jobs.schedule(self.due,path or jobs.TEST_GROUP,body)

    def trigger(self,uid,age=1):
        with jobs.database() as db:
            db.execute('UPDATE jobs SET due=? WHERE id=?',(jobs.stamp(datetime.now()-timedelta(seconds=age)),uid))
        jobs.run(uid)
        return jobs.latest()[0]['status']

    def test_guard(self):
        for invalid in (' ', 'a'*4001, 'ab\0c'):
            with self.assertRaises(ValueError):
                self.book(body=invalid)
        self.register.assert_not_called()

    def test_custom_txt_survives_restart(self):
        base=jobs.DATABASE.parent
        default=base/'日报.txt'
        draft=Draft(default)
        draft.startup()
        self.assertEqual(default.read_bytes(),b'')
        draft.save('原草稿')
        folder=base/'自定义 目录'
        folder.mkdir()
        custom=folder/'第二份.TXT'
        custom.write_text('换一份',encoding='utf-8-sig')
        draft.select(custom,True)
        self.assertEqual(draft.saved,'换一份')
        draft.save('修改后的草稿')
        self.assertEqual(default.read_text('utf8'),'原草稿')
        again=Draft(default)
        again.startup()
        self.assertEqual(again.path,custom)
        self.assertEqual(again.saved,'修改后的草稿')
        again.select(default,True)
        again.startup()
        self.assertEqual(again.saved,'原草稿')

    def test_invalid_txt_keeps_active_file(self):
        base=jobs.DATABASE.parent
        draft=Draft(base/'日报.txt')
        draft.startup()
        draft.save('有效正文')
        with self.assertRaises(FileNotFoundError):
            draft.select(base/'文件不存在.txt',True)
        with self.assertRaises(ValueError):
            draft.select(base/'其他文件.db',True)
        self.assertEqual(draft.saved,'有效正文')
        self.assertEqual(draft.path,draft.default)
        self.assertFalse(draft.settings.exists())

    def test_plus_minute_uses_click_clock(self):
        import runpy
        from unittest.mock import Mock
        app=runpy.run_path(str(jobs.ROOT/'app.pyw'))['App']
        ui=Mock()
        clock=Mock()
        clock.now.side_effect=[datetime(2026,12,31,18,59,23),datetime(2026,12,31,23,59,58)]
        with patch.dict(app.plus_minute.__globals__,datetime=clock):
            app.plus_minute(ui)
            ui.set_time.assert_called_with(datetime(2026,12,31,19,0,23))
            app.plus_minute(ui)
            ui.set_time.assert_called_with(datetime(2027,1,1,0,0,58))

    def test_selection_settles_after_drift(self):
        chat=wecom.Chat.__new__(wecom.Chat)
        chat.cursor=(20,30)
        chat.browsing=True
        chat.started_input=False
        chat.rect=(0,0,1200,900)
        with patch.object(chat,'check_window'), patch.object(wecom.api,'SetCursorPos') as park, \
             patch.object(wecom.api,'GetCursorPos',side_effect=[(22,31),(45,36),(44,36),(46,36)]), \
             patch.object(wecom.time,'monotonic',side_effect=[0,.05,.2,.31]), patch.object(wecom.time,'sleep'):
            chat.guard()
            self.assertEqual(chat.restore_at,(46,36))
            park.assert_called_once_with((600,10))

    def test_pointer_must_match_during_click_and_send(self):
        chat=wecom.Chat.__new__(wecom.Chat)
        chat.cursor=(20,30)
        with patch.object(chat,'check_window'), patch.object(wecom.api,'GetCursorPos',return_value=(21,30)):
            for chat.browsing,chat.started_input,exact in [(True,False,True),(False,False,False),(True,True,False)]:
                with self.assertRaises(RuntimeError):
                    chat.guard(exact=exact)

    def test_continuous_motion_times_out(self):
        chat=wecom.Chat.__new__(wecom.Chat)
        chat.cursor=(20,30)
        chat.browsing=True
        chat.started_input=False
        with patch.object(chat,'check_window'),patch.object(wecom.time,'sleep'), \
             patch.object(wecom.time,'monotonic',side_effect=[0,1,5.1]), \
             patch.object(wecom.api,'GetCursorPos',side_effect=[(22,31),(45,36),(56,36)]):
            with self.assertRaisesRegex(RuntimeError,'5 秒'):
                chat.guard()

    def test_20_and_delay(self):
        day=datetime(2026,12,31,15)
        self.assertEqual(jobs.next_evening(day),day.replace(hour=20))
        self.assertEqual(jobs.next_evening(day.replace(hour=21)),datetime(2027,1,1,20))
        self.assertEqual(jobs.delay_limit('10','分钟'),600)
        self.assertEqual(jobs.delay_limit('15','秒'),15)
        self.assertEqual(jobs.draw_time(self.due,0),self.due)
        for bad in ['-1','3.4','1441','x']:
            with self.assertRaises(ValueError):
                jobs.delay_limit(bad,'分钟')
        base=(self.due+timedelta(days=1)).replace(hour=23,minute=59,second=30,microsecond=0)
        with patch.object(jobs.random,'randint',return_value=60) as pick:
            scheduled=jobs.draw_time(base,60)
            self.assertEqual(scheduled.date(),base.date()+timedelta(days=1))
            uid=jobs.schedule(scheduled,jobs.TEST_GROUP,'延迟自检')
            self.register.assert_called_once_with(uid,scheduled)
            pick.assert_called_once_with(0,60)

    def test_task_command_keeps_exe_path(self):
        exe=r'C:\Tools\WXWork\WXWork.exe'
        with patch.object(jobs,'FROZEN',True):
            path,args=jobs.task_command('job1',exe)
        self.assertEqual(path,sys.executable)
        self.assertEqual(args,'--run job1 --wxwork-exe "C:\\Tools\\WXWork\\WXWork.exe"')
        with patch.object(jobs,'FROZEN',False):
            path,args=jobs.task_command('job1',exe)
        self.assertEqual(path,str(jobs.PYTHONW))
        self.assertTrue(args.endswith('--run job1 --wxwork-exe "C:\\Tools\\WXWork\\WXWork.exe"'))

    def test_run_task_uses_persisted_exe(self):
        exe=Path(r'C:\Tools\WXWork\WXWork.exe')
        seen=[]
        def send(name,profile,body,reserve):
            seen.append(wecom.EXE)
            reserve()
        self.client.side_effect=send
        uid=self.book()
        with jobs.database() as db:
            db.execute('UPDATE jobs SET due=? WHERE id=?',(jobs.stamp(datetime.now()-timedelta(seconds=1)),uid))
        with patch.object(wecom,'EXE',wecom.EXE):
            jobs.run_task(['--run',uid,'--wxwork-exe',str(exe)])
        self.assertEqual(seen,[exe])
        self.assertEqual(jobs.latest()[0]['status'],jobs.DONE)

    def test_load_ui_reports_missing_fields(self):
        folder=self.temp/'ui'
        folder.mkdir()
        np.savez_compressed(folder/'anchors.npz',account=np.zeros((31,31,3),dtype=np.uint8))
        np.savez_compressed(folder/'sections.npz',contact=np.zeros((23,52,3),dtype=np.uint8))
        with self.assertRaisesRegex(RuntimeError,'缺少字段'):
            wecom.load_ui(folder)

    def test_frozen_ui_reads_templates_beside_exe(self):
        ui=wecom.UI
        anchors={key:ui[key] for key in ('account','search','tools','disabled','category')}
        anchors['menu']=np.full((29,180,3),60,dtype=np.uint8)
        np.savez_compressed(self.temp/'anchors.npz',**anchors)
        np.savez_compressed(self.temp/'sections.npz',contact=ui['contact'])
        with patch.object(wecom.sys,'frozen',True,create=True), \
             patch.object(wecom.sys,'executable',str(self.temp/'fake.exe')):
            loaded=wecom.load_ui()
        self.assertEqual(set(loaded),{'account','search','tools','disabled','category','menu','contact'})

    def test_schedule_requires_templates(self):
        error=RuntimeError('缺少界面模板 anchors.npz')
        with patch.object(wecom,'templates',side_effect=error):
            with self.assertRaisesRegex(RuntimeError,'缺少界面模板'):
                self.book()
        self.register.assert_not_called()

    def test_contact_snapshot(self):
        contact=wecom.read_profile(jobs.TEST_GROUP)
        contact.update(name='测试联系人',kind=wecom.CONTACT)
        path=jobs.DATABASE.with_suffix('.npz')
        np.savez_compressed(path,**contact)
        uid=self.book(path)
        self.assertEqual(jobs.latest()[0]['target'],'联系人 · 测试联系人')
        def send_stub(name,profile,body,reserve):
            self.assertEqual(name,'测试联系人')
            self.assertEqual(wecom.kind_of(profile),wecom.CONTACT)
            reserve()
        self.client.side_effect=send_stub
        self.assertEqual(self.trigger(uid),jobs.DONE)
        self.client.assert_called_once()

    def test_section_separation(self):
        group=wecom.read_profile(jobs.TEST_GROUP)
        panel=np.full((360,400,3),32,dtype=np.uint8)
        for key,y in [('contact',9),('category',119)]:
            pic=wecom.UI[key]
            panel[y:y+pic.shape[0],9:9+pic.shape[1]]=pic
        for y in [46,156]:
            panel[y:y+42,16:224]=group['row']
        panel[107,20:370]=46
        panel[217,20:370]=46
        rows=wecom.candidates(panel)
        self.assertEqual([r['kind'] for r in rows],[wecom.CONTACT,wecom.GROUP])
        self.assertEqual(wecom.choose_result(rows,group)['y'],156)
        with self.assertRaises(RuntimeError):
            wecom.choose_result(rows[:1],group)
        with self.assertRaises(RuntimeError):
            wecom.choose_result(rows+rows,group)
        panel[156:182,62:314]=32
        panel[184:192,80:110]=[45,140,242]
        self.assertEqual(len(wecom.candidates(panel)),1)

    def test_unconfirmed_cannot_send(self):
        with self.assertRaises(RuntimeError):
            real_operate('未绑定',dict(name='未绑定',kind=wecom.CONTACT),'不发送',lambda:None)

    def test_early_and_cancel(self):
        uid=self.book()
        jobs.run(uid)
        self.assertEqual(jobs.latest()[0]['status'],jobs.WAIT)
        with self.assertRaises(ValueError):
            self.book()
        jobs.cancel(uid)
        self.assertEqual(self.trigger(uid),jobs.CANCEL)
        self.client.assert_not_called()

    def test_late(self):
        self.assertEqual(self.trigger(self.book(),130),jobs.EXPIRED)
        self.client.assert_not_called()

    def test_snapshot_once(self):
        def fake(name,profile,body,reserve):
            self.assertEqual(name,'测试群')
            self.assertEqual(body,'第一行\n第二行')
            reserve()
        self.client.side_effect=fake
        uid=self.book()
        self.assertEqual(self.trigger(uid),jobs.DONE)
        jobs.run(uid)
        self.client.assert_called_once()
        with jobs.database() as conn:
            self.assertIsNone(conn.execute('SELECT body FROM jobs').fetchone()[0])
        if self.due.date()==datetime.now().date():
            with self.assertRaises(ValueError):
                self.book()

    def test_unsafe(self):
        self.client.side_effect=RuntimeError('群名不一致')
        self.assertEqual(self.trigger(self.book()),jobs.FAIL)

    def test_post_click_error_never_retries(self):
        def fake(name,profile,body,reserve):
            reserve()
            raise RuntimeError('发送后窗口改变')
        self.client.side_effect=fake
        uid=self.book()
        self.assertEqual(self.trigger(uid),jobs.CLICK)
        jobs.run(uid)
        self.client.assert_called_once()

    def test_focus_denied(self):
        self.client.side_effect=RuntimeError('企微未切到前台')
        uid=self.book()
        self.assertEqual(self.trigger(uid),jobs.FAIL)
        self.assertIn('企微未切到前台',jobs.latest()[0]['detail'])
        jobs.run(uid)
        self.client.assert_called_once()

    def test_dry_check_does_not_send(self):
        with patch.object(wecom,'Chat') as chat, patch.object(wecom,'Clipboard'), patch.object(wecom.api,'GetCursorPos',return_value=None):
            real_operate('测试群',wecom.read_profile(jobs.TEST_GROUP))
            chat.return_value.search.assert_called_once()
            chat.return_value.empty.assert_called_once()
            chat.return_value.prepare.assert_not_called()
            chat.return_value.submit.assert_not_called()

    def test_focus_before_body_rechecks_group(self):
        with patch.object(wecom,'Chat') as chat, patch.object(wecom,'interact') as interact, \
             patch.object(wecom,'wait_idle'), patch.object(wecom.time,'sleep'):
            chat.return_value.started_input=False
            interact.side_effect=[wecom.FocusChanged('失去焦点'),'重新定位成功']
            result=real_operate('测试群',wecom.read_profile(jobs.TEST_GROUP),'测试',lambda:None)
            self.assertEqual(result,'重新定位成功')
            self.assertEqual(chat.call_count,2)

    def test_focus_after_body_never_retries(self):
        with patch.object(wecom,'Chat') as chat, patch.object(wecom,'interact') as interact, \
             patch.object(wecom,'wait_idle'):
            chat.return_value.started_input=True
            interact.side_effect=wecom.FocusChanged('失去焦点')
            with self.assertRaises(wecom.FocusChanged):
                real_operate('测试群',wecom.read_profile(jobs.TEST_GROUP),'测试',lambda:None)
            interact.assert_called_once()

    def test_ui_checks(self):
        chat=wecom.Chat.__new__(wecom.Chat)
        chat.dx=chat.dy=0
        chat.tx,chat.ty,chat.title_x=324,861,311
        chat.ref=wecom.read_profile(jobs.TEST_GROUP)
        im=np.zeros((1032,1234,3),dtype=np.uint8)
        im[894:982,326:1047]=[44,44,45]
        for (x,y),piece in [((14,22),wecom.UI['account']),((82,25),wecom.UI['search']),
                            ((311,21),chat.ref['title']),((324,861),wecom.UI['tools']),
                            ((999,982),wecom.UI['disabled'])]:
            h,w=piece.shape[:2]
            im[y:y+h,x:x+w]=piece
        self.assertEqual(chat.empty(im),(999,982))
        im[900:930,400:480]=200
        with self.assertRaises(RuntimeError):
            chat.empty(im)
        im[21:54,311:408]=0
        with self.assertRaises(RuntimeError):
            chat.verify(im)


if __name__=='__main__':
    unittest.main()
