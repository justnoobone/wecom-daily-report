import os
import sys
from pathlib import Path
from tkinter import filedialog
import ctypes
import tkinter as tk
from tkinter import ttk, messagebox as msg, simpledialog
from datetime import datetime, timedelta
from PIL import Image, ImageTk
import numpy as np
import schedule_report as jobs
from wecom import read_profile, operate, kind_of, search_recipients, CONTACT
from drafts import Draft, save_bytes

FONT='Microsoft YaHei UI'
INK='#18263d'
GREY='#566477'
BLUE='#155ec5'
BG='#f0f4f9'
WHITE='#ffffff'


def button(parent,label,func,primary=False):
    return tk.Button(parent,text=label,command=func,bg=BLUE if primary else '#e9eff8',
        fg=WHITE if primary else '#174f98',activeforeground=WHITE,activebackground='#164d98',
        relief='flat',borderwidth=0,padx=14,pady=7,cursor='hand2',font=(FONT,10,'bold' if primary else 'normal'))


def line(parent,text,size=10,color=INK,bold=False,**kwargs):
    return tk.Label(parent,text=text,bg=parent['bg'],fg=color,font=(FONT,size,'bold' if bold else 'normal'),**kwargs)


def row(parent):
    box=tk.Frame(parent,bg=parent['bg'])
    box.pack(fill='x')
    return box


class App:
    def __init__(self,root):
        self.root=root
        root.title('企微日报  ·  本人账号预约')
        icon=jobs.ASSETS/'日报.ico'
        if icon.exists():
            root.iconbitmap(default=str(icon))
            root.iconbitmap(str(icon))
        root.configure(bg=BG)
        root.geometry('760x840')
        root.minsize(730,730)
        root.option_add('*Font',(FONT,10))
        root.report_callback_exception=lambda typ,val,tb:msg.showerror('未完成',str(val),parent=root)
        frame=tk.Frame(root,bg=BG,padx=25,pady=16)
        frame.pack(fill='both',expand=True)
        head=row(frame)
        line(head,'企微日报',18,bold=True).pack(side='left')
        line(head,'本人账号  ·  单次发送',10,GREY).pack(side='left',padx=14,pady=(9,0))
        button(head,'使用说明',self.instructions).pack(side='right')

        config=tk.Frame(frame,bg=WHITE,padx=17,pady=13)
        config.pack(fill='x',pady=(12,8))
        bar=row(config)
        line(bar,'收件人',bold=True).pack(side='left',padx=(0,16))
        self.choice=ttk.Combobox(bar,state='readonly',width=29)
        self.choice.pack(side='left',fill='x',expand=True)
        self.choice.bind('<<ComboboxSelected>>',self.hint)
        button(bar,'搜索并绑定',self.bind).pack(side='left',padx=(10,6))
        button(bar,'检查会话',self.check_chat).pack(side='left')
        self.notice=line(config,'',9,'#975008',anchor='w')
        self.notice.pack(fill='x',pady=(5,11))
        self.reload()
        timing=row(config)
        line(timing,'发送时间',bold=True).pack(side='left',padx=(0,12))
        self.when=ttk.Entry(timing,width=21,font=('Consolas',13))
        self.when.pack(side='left',padx=(0,7))
        button(timing,'20:00',self.evening).pack(side='left',padx=(0,5))
        button(timing,'+1 分钟',self.plus_minute).pack(side='left',padx=(0,12))
        line(timing,'随机等待',bold=True).pack(side='left',padx=(0,8))
        self.delay=tk.StringVar(value='0')
        self.unit=tk.StringVar(value='分钟')
        ttk.Entry(timing,width=6,textvariable=self.delay,justify='center',font=('Consolas',12)).pack(side='left')
        ttk.Combobox(timing,width=5,state='readonly',values=['分钟','秒'],textvariable=self.unit).pack(side='left',padx=5)
        self.range_text=line(config,'',9,GREY,anchor='w')
        self.range_text.pack(fill='x',pady=(5,0))
        self.when.bind('<KeyRelease>',self.show_range)
        self.delay.trace_add('write',self.show_range)
        self.unit.trace_add('write',self.show_range)
        self.evening()

        editor=tk.Frame(frame,bg=WHITE,padx=17,pady=12)
        editor.pack(fill='both',expand=True)
        toolbar=row(editor)
        line(toolbar,'日报正文',11,bold=True).pack(side='left')
        self.count=line(toolbar,'',9,GREY)
        self.count.pack(side='left',padx=12)
        button(toolbar,'重新读取',self.load).pack(side='right')
        button(toolbar,'保存草稿',self.save).pack(side='right',padx=6)
        source=row(editor)
        line(source,'文件',9,GREY).pack(side='left',padx=(0,8))
        self.filename=tk.StringVar()
        ttk.Entry(source,textvariable=self.filename,state='readonly',font=(FONT,9)).pack(side='left',fill='x',expand=True)
        button(source,'选择 TXT',self.choose_txt).pack(side='left',padx=6)
        button(source,'恢复默认',lambda:self.switch(jobs.DRAFT)).pack(side='left')
        box=tk.Frame(editor,bg=WHITE)
        box.pack(fill='both',expand=True,pady=(9,10))
        self.body=tk.Text(box,height=7,width=40,bg='#fafcff',fg=INK,padx=12,pady=9,font=(FONT,11),
                          wrap='char',spacing2=3,spacing3=3,undo=True,relief='flat',highlightthickness=1,
                          highlightbackground='#d7e0ee',highlightcolor=BLUE)
        scroll=ttk.Scrollbar(box,command=self.body.yview)
        self.body.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y')
        self.body.pack(side='left',fill='both',expand=True)
        self.body.bind('<<Modified>>',self.changed)
        self.draft=Draft(jobs.DRAFT)
        try:
            self.draft.startup()
        except (ValueError,OSError,AttributeError,TypeError) as exc:
            self.draft.select(jobs.DRAFT)
            self.root.after(100,lambda reason=str(exc):msg.showwarning('自定义文件不可用','已临时读取默认日报.txt。可重新选择文件或恢复默认。\n'+reason))
        self.show_draft()
        actions=row(editor)
        line(actions,'预约会固定当前正文。修改后请取消原预约，再重新预约。',9,GREY).pack(side='left')
        button(actions,'预约发送',self.schedule,True).pack(side='right')

        ledger=tk.Frame(frame,bg=WHITE,padx=17,pady=11)
        ledger.pack(fill='x',pady=(8,0))
        top=row(ledger)
        line(top,'预约记录',11,bold=True).pack(side='left')
        button(top,'取消待发预约',self.cancel).pack(side='right')
        self.table=ttk.Treeview(ledger,columns=['time','target','state'],show='headings',height=3,selectmode='browse')
        for col,title,width in [('time','计划启动时间',205),('target','收件人',305),('state','状态',125)]:
            self.table.column(col,width=width,anchor='w')
            self.table.heading(col,text=title,anchor='w')
        self.table.pack(fill='x',pady=6)
        self.detail=line(ledger,'',9,GREY,anchor='w',justify='left',wraplength=640)
        self.detail.pack(fill='x')
        self.table.bind('<<TreeviewSelect>>',self.show_detail)
        self.rows=None
        self.refresh()
        root.protocol('WM_DELETE_WINDOW',self.close)

    def reload(self,selected=None):
        self.paths=[]
        names=[]
        for path in sorted([p for p in (jobs.TEST_GROUP,jobs.TARGET,jobs.PERSON) if p.exists()],key=lambda p:p.stat().st_mtime_ns):
            profile=read_profile(path)
            self.paths.append(path)
            names.append(str(profile['name'])+'（测试群）' if path==jobs.TEST_GROUP
                         else kind_of(profile)+' · '+str(profile['name']))
        self.choice['values']=names
        if selected in self.paths:
            self.choice.current(self.paths.index(selected))
        elif self.paths:
            self.choice.current(len(self.paths)-1)
        else:
            self.choice.set('')
        self.hint()

    def hint(self,*_):
        if self.choice.current()<0:
            self.notice.config(text='还没有收件人。点击「搜索并绑定」添加联系人或群聊。')
            return
        self.notice.config(text='以当前企微本人账号发送。请保持桌面解锁，发送时暂停操作鼠标和键盘。')

    def selected_path(self):
        index=self.choice.current()
        if index<0 or index>=len(self.paths):
            raise ValueError('请先点击「搜索并绑定」添加收件人')
        return self.paths[index]

    def set_time(self,t):
        self.when.delete(0,'end')
        self.when.insert(0,t.strftime('%Y-%m-%d %H:%M:%S'))

        self.show_range()

    def evening(self):
        self.set_time(jobs.next_evening(datetime.now()))

    def plus_minute(self):
        self.set_time(datetime.now()+timedelta(minutes=1))

    def show_range(self,*_):
        try:
            base=datetime.fromisoformat(self.when.get().strip())
            seconds=jobs.delay_limit(self.delay.get(),self.unit.get())
            end=base+timedelta(seconds=seconds)
            fmt='%H:%M:%S' if base.date()==end.date() else '%m-%d %H:%M:%S'
            hint=(f'计划启动范围  {base:{fmt}} 至 {end:{fmt}}，确认时随机确定一次。'
                  if seconds else '填 0 按指定时间启动。填 10 分钟则随机延后 0 至 10 分钟，确认前显示具体时间。')
            self.range_text.config(text=hint,fg=GREY)
        except (ValueError,OverflowError):
            self.range_text.config(text='请检查日期、时间和等待值。等待时长为非负整数，最多 24 小时。',fg='#ac4400')

    def text(self):
        return self.body.get('1.0','end-1c')

    def changed(self,*_):
        text=self.text()
        self.count.config(text=f'{len(text)} 字符  /  {len(text.encode())} 字节')
        self.body.edit_modified(False)

    def instructions(self):
        help_win=tk.Toplevel(self.root)
        help_win.title('使用说明')
        body=tk.Text(help_win,width=78,height=28,wrap='char',padx=15,pady=12,spacing3=5,font=(FONT,10))
        sb=ttk.Scrollbar(help_win,command=body.yview)
        body.config(yscrollcommand=sb.set)
        sb.pack(side='right',fill='y')
        body.pack(fill='both',expand=True)
        body.insert('1.0',(jobs.ASSETS/'使用说明.txt').read_text('utf-8-sig'))
        body.config(state='disabled')

    def show_draft(self):
        self.filename.set(str(self.draft.path))
        self.body.delete('1.0','end')
        self.body.insert('1.0',self.draft.saved)
        self.body.edit_reset()
        self.changed()

    def choose_txt(self):
        chosen=filedialog.askopenfilename(parent=self.root,title='选择日报正文文件',
            initialdir=str(self.draft.path.parent),filetypes=[('文本文件','*.txt')])
        if chosen:
            self.switch(Path(chosen))

    def switch(self,path,remember=True):
        if self.text()!=self.draft.saved:
            answer=msg.askyesnocancel('未保存','切换前要先保存当前修改吗？\n选择“否”会放弃编辑区的修改。')
            if answer is None or (answer and not self.save()):
                return
        self.draft.select(path,remember)
        self.show_draft()

    def load(self):
        self.switch(self.draft.path,False)

    def save(self):
        if self.draft.changed_on_disk():
            if not msg.askyesno('文件已变化',f'{self.draft.path} 已在外部修改或删除。用这里的正文覆盖？'):
                return False
        self.draft.save(self.text())
        self.count.config(text='草稿已保存')
        return True

    def close(self):
        if self.text()!=self.draft.saved:
            answer=msg.askyesnocancel('未保存','关闭前将正文保存到日报.txt？')
            if answer is None or (answer and not self.save()):
                return
        self.root.destroy()

    def check_chat(self):
        if any(r['status'] in (jobs.RUN,jobs.WAIT) for r in jobs.latest()):
            raise ValueError('已有待发任务，请等任务结束再检查')
        profile=read_profile(self.selected_path())
        name=str(profile['name'])
        if not msg.askokcancel('检查会话',f'将打开企微并核对「{name}」和输入框，不发送消息。请勿点击其他窗口。'):
            return
        self.root.withdraw()
        self.root.update()
        try:
            operate(name,profile)
        finally:
            self.root.deiconify()
            self.root.lift()
        msg.showinfo('检查通过',f'已定位「{name}」，输入框为空。未发送任何消息。')

    def bind(self):
        if any(r['status'] in (jobs.RUN,jobs.WAIT) for r in jobs.latest()):
            raise ValueError('已有待发任务，请等任务结束或取消后再绑定')
        name=simpledialog.askstring('搜索并绑定','输入联系人的完整姓名或群名。搜索和绑定不会发送消息。',parent=self.root)
        if not name or not name.strip():
            return
        name=name.strip()
        if not msg.askokcancel('客户端搜索','请确认企微已登录、搜索框为空。\n鼠标移动后会等它停稳，请勿点击其他窗口。'):
            return
        self.root.withdraw()
        self.root.update()
        try:
            results=search_recipients(name)
        finally:
            self.root.deiconify()
            self.root.lift()
        chooser=tk.Toplevel(self.root)
        chooser.title('选择收件人')
        chooser.configure(bg=WHITE,padx=18,pady=14)
        chooser.transient(self.root)
        chooser.grab_set()
        line(chooser,'点击要绑定的联系人或群聊',11,bold=True).pack(anchor='w')
        line(chooser,'只显示当前可见的姓名或群名匹配项，请核对头像和部门。',9,GREY).pack(pady=6)
        chooser.images=[]
        def choose(item):
            chooser.destroy()
            self.preview(item)
        grid=tk.Frame(chooser,bg=WHITE)
        grid.pack()
        for i,item in enumerate(results):
            photo=ImageTk.PhotoImage(Image.fromarray(item['row']))
            chooser.images.append(photo)
            tk.Button(grid,image=photo,text=kind_of(item)+'  ',compound='right',command=lambda r=item:choose(r),
                      bg='#e9eff8',fg=INK,cursor='hand2',padx=6,pady=6,relief='flat').grid(row=i%6,column=i//6,padx=4,pady=3)
        button(chooser,'取消',chooser.destroy).pack(pady=(8,0))

    def preview(self,item):
        name=item['name']
        self.root.withdraw()
        self.root.update()
        try:
            info=operate(name,item)
        finally:
            self.root.deiconify()
            self.root.lift()
        popup=tk.Toplevel(self.root)
        popup.title('核对收件人')
        popup.configure(bg=WHITE,padx=20,pady=18)
        popup.transient(self.root)
        line(popup,'请核对'+kind_of(info)+'「'+name+'」的搜索结果和会话标题',11,bold=True).pack(pady=6)
        popup.images=[]
        for img in [info['row'],info['title']]:
            photo=ImageTk.PhotoImage(Image.fromarray(img))
            popup.images.append(photo)
            tk.Label(popup,image=photo,bd=0).pack(pady=6)
        line(popup,'请确认头像、姓名、部门或群名。若无法区分，请关闭窗口。',10,GREY).pack(pady=6)
        def confirm():
            import io
            buffer=io.BytesIO()
            np.savez_compressed(buffer,**info)
            path=jobs.PERSON if kind_of(info)==CONTACT else jobs.TARGET
            save_bytes(path,buffer.getvalue())
            self.reload(path)
            popup.destroy()
        button(popup,'确认绑定',confirm,True).pack(pady=6)
        popup.grab_set()

    def schedule(self):
        try:
            base=datetime.fromisoformat(self.when.get().strip())
            if base.tzinfo:
                raise ValueError()
        except ValueError:
            raise ValueError('请使用本机时间，例如 2026-12-31 20:00:00')
        limit=jobs.delay_limit(self.delay.get(),self.unit.get())
        due=jobs.draw_time(base,limit)
        delta=int((due-base).total_seconds())
        path=self.selected_path()
        text=self.text().strip()
        if not text:
            raise ValueError('请填写日报正文')
        delay_info=(f'随机延后 {delta//60} 分 {delta%60} 秒\n' if limit else '')
        prompt=delay_info+f'{self.choice.get()}\n{due:%Y-%m-%d %H:%M:%S}  ·  只发一次\n\n{text[:160]}'+('…' if len(text)>160 else '')
        prompt+='\n\n将由本人账号发送。企微若要求安全验证，任务会停止。'
        if msg.askokcancel('确认预约并保存草稿',prompt) and self.save():
            jobs.schedule(due,path,text)
            self.refresh_table()
            msg.showinfo('已预约',f'计划启动时间  {due:%Y-%m-%d %H:%M:%S}\n可以关闭本窗口。请保持电脑开机，避免睡眠。\n如需改稿，请先取消预约。')

    def cancel(self):
        waiting=next((r for r in jobs.latest() if r['status']==jobs.WAIT),None)
        if not waiting:
            msg.showinfo('预约记录','当前没有待发预约')
        elif msg.askyesno('取消预约','取消 '+waiting['target']+' '+waiting['due'].replace('T',' ')+' 的预约？'):
            jobs.cancel(waiting['id'])
            self.refresh_table()

    def show_detail(self,*_):
        selected=self.table.selection()
        if selected:
            self.detail.config(text=self.rows[selected[0]]['detail'] or '该预约已取消')

    def refresh_table(self):
        data={r['id']:dict(r) for r in jobs.latest()}
        if self.rows==data:
            return
        self.rows=data
        self.table.delete(*self.table.get_children())
        for uid,v in data.items():
            self.table.insert('','end',iid=uid,values=(v['due'].replace('T',' '),v['target'],v['status']))
        if data:
            self.table.selection_set(next(iter(data)))
            self.show_detail()
        else:
            self.detail.config(text='还没有预约。保存草稿不会触发发送。')

    def refresh(self):
        self.refresh_table()
        self.root.after(2500,self.refresh)


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--run':
        sys.exit(jobs.run_task(sys.argv[1:]))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('WeComReport.Personal.Scheduler')
    root=tk.Tk()
    app=App(root)
    root.mainloop()
