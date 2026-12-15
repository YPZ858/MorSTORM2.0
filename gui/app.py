"""Bilingual desktop workspace for independent and chained MorSTORM modules."""
import argparse
from copy import deepcopy
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import parameters
import raw_crop
import runner
import java_memory


ZH = {
    'MorSTORM Workspace':'MorSTORM 工作台', 'SMLM processing':'单分子定位数据处理',
    'Variant':'版本', 'A frontend':'A 版入口', 'A drift uses the author MATLAB code.':'A 版漂移校正使用原作者 MATLAB 代码。',
    'B runs without MATLAB.':'B 版独立运行，无需 MATLAB。',
    'Workflow and input':'流程与输入', 'Modules run in the order shown.':'按下列顺序运行所选模块。',
    'Localizer':'定位器', 'Drift method':'漂移方法',
    'Table backend':'定位表来源', 'Time bins':'时间箱数', 'Frames per segment':'每段帧数',
    'Render pixel (nm)':'渲染像素（nm）', 'Camera pixel (nm)':'相机像素（nm）',
    'Scope':'处理范围', 'Single file':'单文件', 'Folder':'文件夹', 'Input':'输入',
    'Pre-drift cleanup':'漂移前清理', 'Post-drift refinement':'漂移后精修',
    'Cleaning before drift':'正在进行漂移前清理', 'Refining after drift':'正在进行漂移后精修',
    '{backend} pre-drift cleanup parameters':'{backend} 漂移前清理参数',
    '{backend} post-drift refinement parameters':'{backend} 漂移后精修参数',
    '{group}: no operations enabled; localizations pass through unchanged.':'{group}：未启用操作，原样保留定位数据。',
    'Skip first frames':'跳过开头帧数',
    'Native default':'原版默认值',
    'Skip first {count} frames; keep original frame numbers.':'跳过开头 {count} 帧；保留原始帧号。',
    'Retained input: {frames:,} frames · original frames {first:,}–{last:,}.':'保留输入 {frames:,} 帧 · 原始帧号 {first:,}–{last:,}。',
    'Drift checks use the retained timeline and the localized frames.':'漂移校正检查使用保留时间轴及实际定位帧。',
    'Preparing TIFF input':'正在准备 TIFF 输入',
    'Output parent':'结果父目录', 'Browse':'浏览', 'Restore audit values':'恢复审计参数',
    'Run selected modules':'运行所选模块', 'Run and results':'运行与结果', 'Ready':'就绪',
    'Preparing inputs':'准备输入', 'Checking file':'检查文件', 'Localization':'正在定位',
    'Drift correction':'正在校正漂移', 'Morphology':'MorphoLibJ 形态分析', 'Complete':'完成',
    'Completed with failures':'处理完成，含失败文件', 'Failed':'未完成', 'Check settings':'检查设置',
    'Execution log':'运行日志', 'Open job folder':'打开任务目录', 'Open file result':'打开当前文件结果',
    'A new result folder is created per run.':'每次运行创建独立结果目录。',
    'Selected: {name}':'已选：{name}',
    'Choose modules and a file or folder.':'选择模块及输入文件或文件夹。',
    'Choose a TIFF stack or a folder of TIFF stacks.':'选择 TIFF 堆栈或 TIFF 文件夹。',
    'Choose a CSV/HDF5 localization table or a folder of tables.':'选择 CSV/HDF5 定位表或定位表文件夹。',
    'Choose an existing coordinate table or a folder of tables.':'选择已有坐标表或坐标表文件夹。',
    'Morphology will use the input coordinates as supplied.':'形态分析将直接使用输入坐标。',
    'Morphology will use the uncorrected localization output.':'形态分析将使用未经漂移校正的定位结果。',
    'Confirm camera calibration and segmentation for new data.':'换数据时请核对相机标定和分段。',
    'Search radii {a:g} / {b:g} px · resampling {fold}':'搜索半径 {a:g} / {b:g} px · 重采样 {fold}',
    'Use the full stack for the initial frame check.':'预检使用 TIFF 堆栈帧数，定位后仍会检查有效帧。',
    'Input frame range ends at {frames:,}.':'输入帧范围截至 {frames:,}。',
    'File {index}/{total} · {name}':'文件 {index}/{total} · {name}',
    '{done}/{total} files processed · {time} elapsed':'已处理 {done}/{total} 个文件 · 用时 {time}',
    '{ok} completed · {bad} failed':'{ok} 个完成 · {bad} 个失败',
    'Per-file timeout (min)':'每文件超时（分钟）', '0 = off':'0 = 关闭',
    'Continue after errors':'报错后跳过并继续', 'Stopped on error':'遇到错误，已停止',
    'Skip completed files (folder)':'跳过已完成文件（文件夹）',
    'Checking saved results':'正在检查历史结果',
    'Skipped completed file':'已跳过完成文件',
    'Reused completed results: {path}':'已复用完成结果：{path}',
    'Verifying saved input checksum: {name} ({gib:.2f} GiB); analysis is not being repeated.':'正在验证历史输入校验和：{name}（{gib:.2f} GiB）；此时没有重新分析。',
    '{ok} completed · {skipped} reused · {bad} failed · {timeouts} timed out':'{ok} 个新完成 · {skipped} 个复用 · {bad} 个失败 · {timeouts} 个超时',
    '{ok} completed · {skipped} reused · {bad} failed · {timeouts} timed out · {pending} unstarted':'{ok} 个新完成 · {skipped} 个复用 · {bad} 个失败 · {timeouts} 个超时 · {pending} 个未开始',
    '{ok} completed · {skipped} reused · {bad} failed · {timeouts} timed out · {pending} stopped or unstarted':'{ok} 个新完成 · {skipped} 个复用 · {bad} 个失败 · {timeouts} 个超时 · {pending} 个中止或未开始',
    '{ok} completed · {bad} failed · {timeouts} timed out · {pending} unstarted':'{ok} 个完成 · {bad} 个失败 · {timeouts} 个超时 · {pending} 个未开始',
    'Current file · {time} elapsed':'当前文件 · 用时 {time}',
    'Timed out; skipped':'已超时，跳过此文件',
    '{ok} completed · {bad} failed · {timeouts} timed out':'{ok} 个完成 · {bad} 个失败 · {timeouts} 个超时',
    '{ok} completed · {bad} failed · {timeouts} timed out · {pending} stopped or unstarted':'{ok} 个完成 · {bad} 个失败 · {timeouts} 个超时 · {pending} 个中止或未开始',
    '{n:,} localizations':'{n:,} 个定位点', 'Apply':'应用',
    'Select input file':'选择输入文件', 'Select input folder':'选择输入文件夹', 'Select output parent':'选择结果父目录',
    'Advanced…':'高级参数…', 'Import preset…':'导入预设…', 'Save preset as…':'另存预设…',
    'Parameter':'参数', 'Unit':'单位', 'Value':'当前值', 'Audit default':'实测预设值',
    'Not specified':'未指定', 'Cancel':'取消', 'MorphoLibJ parameters':'MorphoLibJ 参数',
    '{method} parameters':'{method} 参数', 'Preset imported: {name}':'已导入预设：{name}',
    'Preset saved: {name}':'已保存预设：{name}', 'Audit parameters restored.':'已恢复实测参数。',
    'Preset import failed':'导入预设失败', 'Preset save failed':'保存预设失败',
    'Algorithm parameters are shared by A and B.':'A、B 版共用算法参数。',
    'MeanShift · error weighting {weight} · outlier threshold {threshold:g} nm':'MeanShift · 误差加权 {weight} · 离群阈值 {threshold:g} nm',
    'on':'开启', 'off':'关闭',
    'Fiji path':'Fiji 路径', 'Choose Fiji application folder':'选择 Fiji 程序目录',
    'Fiji path saved.':'已保存 Fiji 路径。', 'Check Fiji path':'检查 Fiji 路径',
    'Java heap limit':'Java 堆内存上限',
    '% physical RAM · default 50%':'% 物理内存 · 默认 50%',
    'RAM {ram:.1f} GiB · Java max {heap:.1f} GiB':'物理内存 {ram:.1f} GiB · Java 上限 {heap:.1f} GiB',
    'Enter 10–75%; heap is a per-JVM ceiling.':'请输入 10–75%；此值为每个 JVM 的堆内存上限。',
    'Physical RAM could not be detected.':'无法检测物理内存。',
    'Java memory setting saved.':'已保存 Java 内存设置。',
    'Check Java memory':'检查 Java 内存设置',
    'Default':'默认值',
    'Fit TIFF movie':'定位 TIFF 堆栈', 'Import localizations…':'导入定位表…',
    'Correct drift':'漂移校正', 'Measure morphology':'形态分析',
    'Post-fitting':'定位后处理', 'ThunderSTORM reconstruction':'ThunderSTORM 重建',
    'Reconstruction':'正在重建', 'Post-fitting in progress':'正在进行定位后处理',
    '{backend} post-fitting parameters':'{backend} 定位后处理参数',
    'Stop':'中止', 'Exit':'退出', 'Stopping':'正在中止', 'Cancelled':'已中止',
    'Stop and exit?':'中止任务并退出？', 'Stop this run and close the workspace?':'中止本次任务并关闭工作台？',
    'Save last parameters?':'保存本次参数？',
    'Save this run’s settings as the last-used preset?':'将本次运行的参数自动保存为「上次参数」？',
    'Load last parameters':'载入上次参数', 'Last parameters saved.':'已保存上次参数。',
    'Crop by percentage…':'按比例裁剪…', 'Crop active…':'已设裁剪…', 'Crop TIFF input':'裁剪 TIFF 输入',
    'Full image':'整图', 'Centered {percent}%':'居中 {percent}%',
    'Left':'左边界', 'Top':'上边界', 'Right':'右边界', 'Bottom':'下边界',
    'Enter the edges as percentages from the top-left corner. The same region applies to every frame.':'按距左上角的百分比设置四条边。所有帧使用同一区域。',
    'Use the same percentages for each TIFF in a folder.':'处理文件夹时，每个 TIFF 按自身尺寸应用同一比例。',
    'X {left:g}–{right:g}% · Y {top:g}–{bottom:g}%':'X {left:g}–{right:g}% · Y {top:g}–{bottom:g}%',
    'Crop edges must be between 0 and 100%, with left < right and top < bottom.':'边界须在 0–100% 之间，且左小于右、上小于下。',
    'Crop edges must be numbers.':'请输入数字作为裁剪边界。',
    'Cropping TIFF':'正在裁剪 TIFF',
    'Cropped {frames:,} frames to {width} × {height} px · original XY origin ({left}, {top}) px':'已裁剪 {frames:,} 帧至 {width} × {height} 像素 · 原图 XY 起点 ({left}, {top}) 像素',
    '{ok} completed · {bad} failed · {pending} stopped or unstarted':'{ok} 个完成 · {bad} 个失败 · {pending} 个中止或未开始',
}
STAGE_TEXT = {'resume':'Checking saved results','crop':'Preparing TIFF input','localize':'Localization','pre_drift_postfit':'Cleaning before drift',
              'drift':'Drift correction','postfit':'Refining after drift',
              'reconstruct':'Reconstruction','morphology':'Morphology'}
WORKFLOW_LABELS = dict(zip(runner.MODULES,('Fit TIFF movie','Pre-drift cleanup','Correct drift','Post-drift refinement',
                                         'ThunderSTORM reconstruction','Measure morphology')))
BG, WHITE, INK, MUTED, BLUE, ICE, EDGE = '#edf2f6','#ffffff','#17324a','#5d7283','#126b8d','#e8f4fa','#d2dfe9'


class Workspace:
    def __init__(self, root, language):
        self.root = root
        self.lang = language
        root.title(self.t('MorSTORM Workspace'))
        root.geometry('1180x790')
        root.minsize(1050,740)
        root.configure(bg=BG)
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.version,self.a_entry = tk.StringVar(value='B'),tk.StringVar(value='Python')
        self.backend,self.preset = tk.StringVar(value='ThunderSTORM'),tk.StringVar(value='ThunderSTORM')
        self.method = tk.StringVar(value='MeanShift')
        self.modules = {stage:tk.BooleanVar(value=stage in runner.DEFAULT_MODULES) for stage in runner.MODULES}
        self.scope = tk.StringVar(value=self.t('Single file'))
        self.source = tk.StringVar()
        self.output = tk.StringVar(value=str(runner.WORK/'runs-v2'))
        self.fiji = tk.StringVar()
        self.fiji_saved = None
        self.java_memory_percent = tk.StringVar(value='50')
        self.java_memory_saved = None
        self.java_memory_preview = tk.StringVar()
        self.last_preset = runner.settings_path().with_name('last-parameters.local.json')
        self.pixel,self.period,self.render_pixel = tk.StringVar(value='103.5'),tk.StringVar(value='100'),tk.StringVar(value='10')
        self.period_label = tk.StringVar()
        self.hint,self.preview,self.version_note = tk.StringVar(),tk.StringVar(),tk.StringVar()
        self.phase,self.detail = tk.StringVar(value=self.t('Ready')),tk.StringVar(value=self.t('Choose modules and a file or folder.'))
        self.result_path = tk.StringVar(value=self.t('A new result folder is created per run.'))
        self.count_text = tk.StringVar()
        self.file_time_text = tk.StringVar()
        self.file_timeout = tk.StringVar(value='0')
        self.continue_errors = tk.BooleanVar(value=False)
        self.skip_completed = tk.BooleanVar(value=True)
        self.reused_current = False
        self.file_started = None
        self.queue = Queue()
        self.running = False
        self.cancel = Event()
        self.exit_pending = False
        self.controls = []
        self.parameter_edits = {}
        self.crop_region = None
        self.skip_frames = tk.StringVar(value='0')
        self.camera_reference = None
        self.profile = None
        self.job = self.current = None
        self.offsets = {}
        self.done = self.total = 0
        self.started = 0
        self.style()
        self.build()
        try:
            settings = runner.local_settings()
            self.fiji_saved = settings.get('fiji_dir', '')
            self.fiji.set(self.fiji_saved)
            self.java_memory_saved = java_memory.validate_percent(settings.get('java_memory_percent', 50))
            self.java_memory_percent.set(parameters.display(self.java_memory_saved))
        except (OSError, ValueError) as error:
            self.detail.set(str(error))
        self.sync(reset=True)
        self.source.trace_add('write',self.update_hint)
        self.poll_token=root.after(250,self.poll)

    def t(self, text, **values):
        return (ZH.get(text,text) if self.lang=='zh' else text).format(**values)

    def style(self):
        s=ttk.Style(self.root)
        s.theme_use('clam')
        s.configure('.',font=('Microsoft YaHei UI',10),background=WHITE,foreground=INK)
        s.configure('Panel.TFrame',background=WHITE)
        s.configure('Heading.TLabel',font=('Microsoft YaHei UI',14,'bold'),background=WHITE,foreground=INK)
        s.configure('Hint.TLabel',font=('Microsoft YaHei UI',9),background=WHITE,foreground=MUTED)
        s.configure('Preview.TLabel',font=('Microsoft YaHei UI',9),background=ICE,foreground=INK,padding=(9,6))
        s.configure('Status.TLabel',font=('Microsoft YaHei UI',12,'bold'),background=ICE,foreground=BLUE,padding=(10,8))
        s.configure('TCombobox',padding=3,fieldbackground=WHITE,bordercolor=EDGE)
        s.map('TCombobox',fieldbackground=[('readonly',WHITE),('disabled',BG)])
        s.configure('TEntry',padding=3,fieldbackground=WHITE,bordercolor=EDGE)
        s.configure('TButton',padding=(8,4),background='#f6fafc',bordercolor=EDGE)
        s.configure('Start.TButton',padding=(9,7),background=BLUE,foreground='white',bordercolor=BLUE,
                    font=('Microsoft YaHei UI',10,'bold'))
        s.map('Start.TButton',background=[('disabled','#a3b8c3'),('active','#095b79')],foreground=[('disabled','white')])
        s.configure('Horizontal.TProgressbar',background=BLUE,troughcolor=ICE,bordercolor=EDGE)

    def label(self,parent,text,**kw):
        return ttk.Label(parent,text=self.t(text),**kw)

    def combo(self,parent,var,values,callback=None,width=15):
        c=ttk.Combobox(parent,textvariable=var,values=values,state='readonly',width=width)
        if callback:
            c.bind('<<ComboboxSelected>>',lambda _event:callback())
        self.controls.append(c)
        return c

    def entry(self,parent,var,width=13):
        e=ttk.Entry(parent,textvariable=var,width=width)
        self.controls.append(e)
        return e

    def button(self,parent,text,fn,**kw):
        b=ttk.Button(parent,text=self.t(text),command=fn,**kw)
        self.controls.append(b)
        return b

    def build(self):
        top=tk.Frame(self.root,bg=INK,padx=18,pady=10)
        top.pack(fill='x')
        tk.Label(top,text=self.t('MorSTORM Workspace'),bg=INK,fg='white',font=('Microsoft YaHei UI',20,'bold')).pack(side='left')
        engine=ttk.Frame(top,padding=(9,5))
        engine.pack(side='right')
        self.label(engine,'Variant').grid(row=0,column=0,padx=(0,7))
        for i,version in enumerate(('A','B'),1):
            b=ttk.Radiobutton(engine,text=version,value=version,variable=self.version,command=self.sync)
            b.grid(row=0,column=i,padx=(0,6)); self.controls.append(b)
        self.label(engine,'A frontend').grid(row=0,column=3,padx=(8,5))
        self.engine_combo=self.combo(engine,self.a_entry,('Python','MATLAB'),width=8)
        self.engine_combo.grid(row=0,column=4)
        ttk.Label(engine,textvariable=self.version_note,style='Hint.TLabel').grid(row=1,column=0,columnspan=5,sticky='w',pady=(2,0))

        paths=ttk.Frame(self.root,padding=(16,5))
        paths.pack(fill='x')
        self.label(paths,'Fiji path').pack(side='left',padx=(0,8))
        fiji_entry=self.entry(paths,self.fiji)
        fiji_entry.pack(side='left',fill='x',expand=True)
        fiji_entry.bind('<FocusOut>',lambda _e:self.persist_fiji())
        fiji_entry.bind('<Return>',lambda _e:self.persist_fiji(report=True))
        self.button(paths,'Browse',self.choose_fiji).pack(side='left',padx=(6,0))

        memory=ttk.Frame(self.root,padding=(16,2))
        memory.pack(fill='x')
        self.label(memory,'Java heap limit').pack(side='left',padx=(0,8))
        self.java_memory_entry=ttk.Spinbox(memory,textvariable=self.java_memory_percent,
                                         from_=10,to=75,increment=5,width=6,
                                         command=self.persist_java_memory)
        self.java_memory_entry.pack(side='left')
        self.controls.append(self.java_memory_entry)
        self.label(memory,'% physical RAM · default 50%',style='Hint.TLabel').pack(side='left',padx=8)
        ttk.Label(memory,textvariable=self.java_memory_preview,style='Hint.TLabel').pack(side='left',padx=6)
        self.java_memory_entry.bind('<FocusOut>',lambda _e:self.persist_java_memory())
        self.java_memory_entry.bind('<Return>',lambda _e:self.persist_java_memory(report=True))
        self.java_memory_percent.trace_add('write',lambda *_:self.update_java_memory_preview())
        self.update_java_memory_preview()

        body=tk.Frame(self.root,bg=BG,padx=12,pady=11)
        body.pack(fill='both',expand=True)
        body.columnconfigure(0,weight=7,uniform='panel'); body.columnconfigure(1,weight=5,uniform='panel')
        body.rowconfigure(0,weight=1)
        left_shell=ttk.Frame(body,style='Panel.TFrame')
        left_shell.grid(row=0,column=0,sticky='nsew',padx=(0,6))
        left_shell.columnconfigure(0,weight=1); left_shell.rowconfigure(0,weight=1)
        self.left_canvas=tk.Canvas(left_shell,background=WHITE,highlightthickness=0,width=1,height=1)
        self.left_canvas.grid(row=0,column=0,sticky='nsew')
        left_scroll=ttk.Scrollbar(left_shell,command=self.left_canvas.yview)
        left_scroll.grid(row=0,column=1,sticky='ns')
        self.left_canvas.configure(yscrollcommand=left_scroll.set)
        left=ttk.Frame(self.left_canvas,style='Panel.TFrame',padding=13)
        self.left_content=left
        left_window=self.left_canvas.create_window(0,0,window=left,anchor='nw')
        self.left_canvas.bind('<Configure>',lambda e:self.left_canvas.itemconfigure(left_window,width=e.width))
        left.bind('<Configure>',lambda _e:self.left_canvas.configure(scrollregion=self.left_canvas.bbox('all')))
        def scroll_workflow(event):
            if str(event.widget).startswith(str(left)+'.') and event.widget.winfo_class() not in ('TCombobox','Text','Treeview'):
                self.left_canvas.yview_scroll(-1 if event.delta>0 else 1,'units')
                return 'break'
        self.root.bind('<MouseWheel>',scroll_workflow,add='+')
        right=ttk.Frame(body,style='Panel.TFrame',padding=13)
        right.grid(row=0,column=1,sticky='nsew',padx=(6,0))
        left.columnconfigure(1,weight=1); right.columnconfigure(0,weight=1); right.rowconfigure(6,weight=1)

        self.label(left,'Workflow and input',style='Heading.TLabel').grid(row=0,column=0,columnspan=3,sticky='w')
        self.label(left,'Modules run in the order shown.',style='Hint.TLabel').grid(row=1,column=0,columnspan=3,sticky='w',pady=(3,5))
        stage_rows={stage:row for row,stage in enumerate(runner.MODULES,2)}
        for stage,row in stage_rows.items():
            b=ttk.Checkbutton(left,text=self.t(WORKFLOW_LABELS[stage]),variable=self.modules[stage],command=self.sync)
            b.grid(row=row,column=0,sticky='w',pady=4); self.controls.append(b)
        loc=ttk.Frame(left); loc.grid(row=2,column=1,columnspan=3,sticky='ew',padx=(7,0))
        self.loc_combo=self.combo(loc,self.backend,runner.BACKENDS,self.sync,width=17)
        self.loc_combo.pack(side='left',padx=(0,6))
        self.camera_button=self.button(loc,'Advanced…',lambda:self.edit_parameters(self.profile.backend))
        self.camera_button.pack(side='left')
        self.prefit_button=self.button(left,'Advanced…',lambda:self.edit_parameters(f'{self.profile.backend} pre-drift'))
        self.prefit_button.grid(row=stage_rows['pre_drift_postfit'],column=1,sticky='w',padx=(7,0))
        drift=ttk.Frame(left); drift.grid(row=stage_rows['drift'],column=1,columnspan=3,sticky='ew',padx=(7,0))
        self.method_combo=self.combo(drift,self.method,tuple(runner.METHODS),self.sync,width=13)
        self.label(drift,'Drift method',style='Hint.TLabel').grid(row=0,column=0,sticky='w')
        self.method_combo.grid(row=1,column=0,sticky='w',padx=(0,6))
        self.preset_combo=self.combo(drift,self.preset,runner.BACKENDS,self.sync,width=15)
        self.label(drift,'Table backend',style='Hint.TLabel').grid(row=0,column=1,sticky='w')
        self.preset_combo.grid(row=1,column=1,sticky='w')
        self.drift_button=self.button(drift,'Advanced…',lambda:self.edit_parameters(self.profile.method),width=10)
        self.drift_button.grid(row=1,column=2,sticky='w',padx=(4,0))
        self.postfit_button=self.button(left,'Advanced…',lambda:self.edit_parameters(f'{self.profile.backend} postfit'))
        self.postfit_button.grid(row=stage_rows['postfit'],column=1,sticky='w',padx=(7,0))
        self.reconstruct_button=self.button(left,'Advanced…',lambda:self.edit_parameters('reconstruction'))
        self.reconstruct_button.grid(row=stage_rows['reconstruct'],column=1,sticky='w',padx=(7,0))
        morph=ttk.Frame(left); morph.grid(row=stage_rows['morphology'],column=1,columnspan=3,sticky='w',padx=(7,0))
        self.label(morph,'Render pixel (nm)').pack(side='left',padx=(0,6))
        self.render_entry=self.entry(morph,self.render_pixel,6); self.render_entry.pack(side='left')
        self.morph_button=self.button(morph,'指标与参数…' if self.lang=='zh' else 'Metrics & parameters…',lambda:self.edit_parameters('morphology'),width=19)
        self.morph_button.pack(side='left',padx=(6,0))
        footer=2+len(runner.MODULES)
        ttk.Separator(left).grid(row=footer,column=0,columnspan=4,sticky='ew',pady=6)
        self.label(left,'Scope').grid(row=footer+1,column=0,sticky='w',pady=3)
        scope_row=ttk.Frame(left)
        scope_row.grid(row=footer+1,column=1,columnspan=3,sticky='ew',pady=3)
        self.combo(scope_row,self.scope,(self.t('Single file'),self.t('Folder')),self.sync,width=11).pack(side='left')
        self.label(scope_row,'Skip first frames').pack(side='left',padx=(10,5))
        self.skip_entry=self.entry(scope_row,self.skip_frames,6)
        self.skip_entry.pack(side='left')
        digit_check=self.root.register(lambda text:not text or text.isascii() and text.isdigit())
        self.skip_entry.configure(validate='key',validatecommand=(digit_check,'%P'))
        def update_skip(_event=None):
            if self.running:
                return
            if not self.skip_frames.get():
                self.skip_frames.set('0')
            self.sync()
        self.skip_entry.bind('<FocusOut>',update_skip)
        self.skip_entry.bind('<Return>',update_skip)
        self.input_entry=self.path_row(left,footer+2,'Input',self.source,self.choose_input)
        self.crop_button=self.button(left,'Crop by percentage…',self.edit_crop)
        self.crop_button.grid(row=footer+2,column=3,padx=(5,0),pady=3)
        self.out_entry=self.path_row(left,footer+3,'Output parent',self.output,self.choose_output)
        settings=ttk.Frame(left); settings.grid(row=footer+4,column=0,columnspan=3,sticky='ew',pady=(6,4))
        self.label(settings,'Camera pixel (nm)').pack(side='left',padx=(0,5))
        self.entry(settings,self.pixel,7).pack(side='left',padx=(0,11))
        ttk.Label(settings,textvariable=self.period_label).pack(side='left',padx=(0,5))
        self.period_entry=self.entry(settings,self.period,7); self.period_entry.pack(side='left')
        presets=ttk.Frame(left); presets.grid(row=footer+5,column=0,columnspan=3,sticky='ew',pady=(2,6))
        self.button(presets,'Import preset…',self.import_preset).pack(side='left',padx=(0,5))
        self.save_button=self.button(presets,'Save preset as…',self.save_preset)
        self.save_button.pack(side='left',padx=(0,5))
        self.button(presets,'Restore audit values',self.restore_audit).pack(side='left')
        quick=ttk.Frame(left); quick.grid(row=footer+6,column=0,columnspan=4,sticky='ew',pady=(0,5))
        self.button(quick,'Import localizations…',self.import_localizations).pack(side='left',padx=(0,6))
        self.last_button=self.button(quick,'Load last parameters',lambda:self.import_preset(self.last_preset))
        self.last_button.pack(side='left')
        self.camera_reference_button=self.button(
            quick,'预估 offset / photons2adu…' if self.lang=='zh' else 'Estimate offset / photons2adu…',self.edit_camera_reference)
        self.camera_reference_button.pack(side='left',padx=(6,0))
        hint=ttk.Label(left,textvariable=self.hint,style='Hint.TLabel',wraplength=470,justify='left')
        hint.grid(row=footer+7,column=0,columnspan=4,sticky='ew',pady=(2,6))
        preview=ttk.Label(left,textvariable=self.preview,style='Preview.TLabel',wraplength=470,justify='left')
        preview.grid(row=footer+8,column=0,columnspan=4,sticky='ew',pady=(0,7))
        left.bind('<Configure>',lambda e:self.resize_labels(e.width,(hint,preview)),add='+')
        self.label(right,'Run and results',style='Heading.TLabel').grid(row=0,column=0,sticky='w',pady=(0,8))
        ttk.Label(right,textvariable=self.phase,style='Status.TLabel').grid(row=1,column=0,sticky='ew')
        detail=ttk.Label(right,textvariable=self.detail,style='Hint.TLabel',wraplength=440,justify='left')
        detail.grid(row=2,column=0,sticky='ew',pady=(6,4))
        self.progress=ttk.Progressbar(right,mode='determinate',maximum=1,value=0)
        self.progress.grid(row=3,column=0,sticky='ew')
        timing=ttk.Frame(right); timing.grid(row=4,column=0,sticky='ew',pady=(4,6))
        ttk.Label(timing,textvariable=self.count_text,style='Hint.TLabel').grid(row=0,column=0,columnspan=3,sticky='w')
        ttk.Label(timing,textvariable=self.file_time_text,style='Hint.TLabel').grid(row=1,column=0,columnspan=3,sticky='w')
        self.label(timing,'Per-file timeout (min)',style='Hint.TLabel').grid(row=2,column=0,sticky='w',padx=(0,7))
        self.timeout_entry=self.entry(timing,self.file_timeout,7)
        self.timeout_entry.grid(row=2,column=1,sticky='w')
        self.timeout_entry.bind('<FocusOut>',self.commit_timeout)
        self.timeout_entry.bind('<Return>',self.commit_timeout)
        self.label(timing,'0 = off',style='Hint.TLabel').grid(row=2,column=2,sticky='w',padx=(7,0))
        self.continue_errors_check=ttk.Checkbutton(timing,text=self.t('Continue after errors'),variable=self.continue_errors)
        self.continue_errors_check.grid(row=3,column=0,columnspan=3,sticky='w',pady=(3,0))
        self.controls.append(self.continue_errors_check)
        self.skip_completed_check=ttk.Checkbutton(timing,text=self.t('Skip completed files (folder)'),variable=self.skip_completed)
        self.skip_completed_check.grid(row=4,column=0,columnspan=3,sticky='w',pady=(3,0))
        self.controls.append(self.skip_completed_check)
        self.label(right,'Execution log').grid(row=5,column=0,sticky='w',pady=(1,4))
        frame=ttk.Frame(right); frame.grid(row=6,column=0,sticky='nsew'); frame.columnconfigure(0,weight=1); frame.rowconfigure(0,weight=1)
        self.log=tk.Text(frame,width=32,height=12,bg='#f7fafc',fg=INK,font=('Consolas',9),bd=0,padx=7,pady=7,wrap='word',state='disabled')
        self.log.grid(row=0,column=0,sticky='nsew')
        scroll=ttk.Scrollbar(frame,command=self.log.yview); scroll.grid(row=0,column=1,sticky='ns'); self.log.configure(yscrollcommand=scroll.set)
        result=ttk.Label(right,textvariable=self.result_path,style='Hint.TLabel',wraplength=440,justify='left')
        result.grid(row=7,column=0,sticky='ew',pady=(6,6))
        right.bind('<Configure>',lambda e:self.resize_labels(e.width,(detail,result)))
        actions=ttk.Frame(right); actions.grid(row=8,column=0,sticky='ew')
        self.open_job=ttk.Button(actions,text=self.t('Open job folder'),command=lambda:self.open_path(self.job.output),state='disabled')
        self.open_job.pack(side='left',padx=(0,6))
        self.open_file=ttk.Button(actions,text=self.t('Open file result'),command=lambda:self.open_path(self.current),state='disabled')
        self.open_file.pack(side='left')
        self.exit_button=ttk.Button(actions,text=self.t('Exit'),command=self.close)
        self.exit_button.pack(side='right')
        self.stop_button=ttk.Button(actions,text=self.t('Stop'),command=self.stop,state='disabled')
        self.stop_button.pack(side='right',padx=6)
        self.start_button=self.button(right,'Run selected modules',self.start,style='Start.TButton')
        self.start_button.grid(row=9,column=0,sticky='ew',pady=(8,0))

    @staticmethod
    def resize_labels(width,labels):
        for label in labels:
            label.configure(wraplength=max(300,width-44))

    def path_row(self,parent,row,label,var,callback):
        self.label(parent,label).grid(row=row,column=0,sticky='w',pady=3,padx=(0,7))
        entry=self.entry(parent,var,20); entry.grid(row=row,column=1,sticky='ew',pady=3)
        self.button(parent,'Browse',callback).grid(row=row,column=2,padx=(5,0),pady=3)
        return entry

    def selected(self):
        return tuple(stage for stage in runner.MODULES if self.modules[stage].get())

    def folder_mode(self):
        return self.scope.get()==self.t('Folder')

    def commit_timeout(self,_event=None):
        if not self.running:
            self.file_timeout.set(self.file_timeout.get().strip() or '0')
            self.sync()

    def sync(self,reset=False):
        chosen=self.selected()
        raw='localize' in chosen
        drift='drift' in chosen
        morph='morphology' in chosen
        postfit='postfit' in chosen
        prefit='pre_drift_postfit' in chosen
        reconstruct='reconstruct' in chosen
        before=self.profile or getattr(self,'last_valid_profile',None)
        backend=self.backend.get() if raw else self.preset.get()
        if raw:
            self.preset.set(backend)
        try:
            self.profile=runner.load_profile('raw' if raw else 'cached',backend,runner.METHODS[self.method.get()])
            self.audit_profile=runner.Profile(self.profile.mode,self.profile.backend,self.profile.method,
                                              deepcopy(self.profile.config))
            self.profile.config['file_timeout_minutes']=runner.file_timeout_minutes({'file_timeout_minutes':self.file_timeout.get()})
            self.profile.config['continue_on_error']=self.continue_errors.get()
            self.profile.config['folder_skip_completed']=self.skip_completed.get()
            self.profile.config['java_memory_percent']=java_memory.validate_percent(self.java_memory_percent.get())
            panels=(self.profile.method,'morphology',f'{backend} pre-drift',f'{backend} postfit','reconstruction')
            if raw:
                panels=(backend,*panels)
                skipped=raw_crop.validate_skip(self.skip_frames.get())
                if skipped:
                    self.profile.config['raw_skip_frames']=skipped
                if self.crop_region:
                    self.profile.config['raw_crop']=self.crop_region.copy()
            for panel in panels:
                edits=self.parameter_edits.get(parameters.section_key(panel,backend))
                if edits or panel in parameters.STAGE_DEFAULTS:
                    parameters.set_values(self.profile.config,panel,edits or parameters.values(self.profile.config,panel))
            if raw and backend=='ThunderSTORM' and self.camera_reference:
                from camera_reference import matches_settings
                if matches_settings(parameters.values(self.profile.config,backend),self.camera_reference):
                    self.profile.config['camera_reference']=deepcopy(self.camera_reference)
            self.last_valid_profile=self.profile
        except (OSError,ValueError) as error:
            self.profile=None
            self.detail.set(str(error))
        changed_kind=self.profile is not None and (before is None or before.mode!=self.profile.mode)
        if self.profile is not None and (changed_kind or self.folder_mode()!=getattr(self,'was_folder',False)):
            path=str(self.profile.source) if raw and not self.folder_mode() and self.profile and self.profile.source else ''
            self.source.set(path)
            self.input_entry.xview_moveto(1)
        if self.profile is not None:
            self.was_folder=self.folder_mode()
        if self.profile and (reset or changed_kind or before.backend!=self.profile.backend or before.method!=self.profile.method):
            self.period.set(str(self.profile.period))
        if reset and self.profile:
            self.pixel.set(str(self.profile.config['input']['pixel_size_nm']))
            self.render_pixel.set(str(self.profile.config['render']['pixel_size_nm']))
        self.period_label.set(self.t('Time bins' if self.method.get()=='MeanShift' else 'Frames per segment'))
        self.version_note.set(self.t('A drift uses the author MATLAB code.' if self.version.get()=='A' else 'B runs without MATLAB.'))
        ready=self.profile is not None
        self.crop_button.configure(text=self.t('Crop active…' if raw and self.crop_region else 'Crop by percentage…'))
        for widget,on in ((self.engine_combo,self.version.get()=='A'),(self.loc_combo,raw),(self.camera_button,raw and ready),
                          (self.crop_button,raw and ready),
                          (self.skip_entry,raw and ready),
                          (self.camera_reference_button,raw and ready and backend=='ThunderSTORM'),
                          (self.method_combo,drift),(self.preset_combo,(drift or prefit or postfit) and not raw),(self.period_entry,drift),
                          (self.drift_button,drift and ready),(self.morph_button,morph and ready),
                          (self.prefit_button,prefit and ready),(self.postfit_button,postfit and ready),(self.reconstruct_button,reconstruct and ready),
                          (self.last_button,self.last_preset.is_file()),
                          (self.skip_completed_check,self.folder_mode()),
                          (self.render_entry,morph),(self.start_button,bool(chosen) and ready),(self.save_button,bool(chosen) and ready)):
            widget.state(['!disabled'] if on else ['disabled'])
        self.update_hint()
        lines=[self.t('Algorithm parameters are shared by A and B.'),self.t('Confirm camera calibration and segmentation for new data.')]
        if self.profile and self.profile.config.get('camera_reference'):
            lines.append('offset / photons2adu 预估 · 噪声等效计数' if self.lang=='zh' else 'Estimated offset / photons2adu · noise-equivalent counts')
        if self.profile and (prefit or postfit):
            from table_stages import cleanup_is_noop
            cleanup_config={**self.profile.config,'parameter_preset':backend}
            for stage in ('pre_drift_postfit','postfit'):
                if stage in chosen and cleanup_is_noop(cleanup_config,stage):
                    lines.append(self.t('{group}: no operations enabled; localizations pass through unchanged.',
                                        group=self.t(WORKFLOW_LABELS[stage])))
        if self.profile and drift:
            if self.profile.method=='meanshift':
                p=parameters.values(self.profile.config,'meanshift')
                lines.append(self.t('MeanShift · error weighting {weight} · outlier threshold {threshold:g} nm',
                                    weight=self.t('on' if p['calc_error'] else 'off'),threshold=p['outlier_error']))
            elif self.profile.method in ('npcloud','rrnpcloud'):
                p=self.profile.config['drift']['parameters']['npcloud']
                lines.append(self.t('Search radii {a:g} / {b:g} px · resampling {fold}',a=p['MaxSearchRadius_Pix1'],b=p['MaxSearchRadius_Pix2'],fold=p['ReSampleFold']))
        if morph and not drift and not prefit and not postfit:
            lines.append(self.t('Morphology will use the uncorrected localization output.' if raw else 'Morphology will use the input coordinates as supplied.'))
        self.preview.set('\n'.join(lines))

    def update_hint(self,*_args):
        hint=self.t('Choose a TIFF stack or a folder of TIFF stacks.' if self.modules['localize'].get() else
                    'Choose a CSV/HDF5 localization table or a folder of tables.' if self.modules['drift'].get() else
                    'Choose an existing coordinate table or a folder of tables.')
        source=self.source.get().strip()
        if source:
            hint+='\n'+self.t('Selected: {name}',name=Path(source).name or source)
        if self.modules['localize'].get() and self.crop_region:
            hint+='\n'+self.t('X {left:g}–{right:g}% · Y {top:g}–{bottom:g}%',**self.crop_region)
        if self.modules['localize'].get() and self.skip_frames.get() not in ('', '0'):
            hint+='\n'+self.t('Skip first {count} frames; keep original frame numbers.',count=self.skip_frames.get())
        self.hint.set(hint)

    def choose_input(self):
        if self.folder_mode():
            path=filedialog.askdirectory(parent=self.root,title=self.t('Select input folder'))
        else:
            kinds=[('TIFF','*.tif *.tiff')] if self.modules['localize'].get() else [('CSV / HDF5','*.csv *.hdf5 *.h5')]
            path=filedialog.askopenfilename(parent=self.root,title=self.t('Select input file'),filetypes=kinds)
        if path:
            self.source.set(path)
            self.input_entry.xview_moveto(1)

    def choose_output(self):
        path=filedialog.askdirectory(parent=self.root,title=self.t('Select output parent'))
        if path:
            self.output.set(path)
            self.out_entry.xview_moveto(1)

    def edit_camera_reference(self):
        from camera_dialog import CameraReferenceDialog
        CameraReferenceDialog(self)

    def edit_crop(self):
        dialog = tk.Toplevel(self.root)
        dialog.title(self.t('Crop TIFF input'))
        dialog.transient(self.root)
        dialog.grab_set()
        panel = ttk.Frame(dialog, padding=14)
        panel.pack(fill='both', expand=True)
        self.label(panel, 'Enter the edges as percentages from the top-left corner. The same region applies to every frame.',
                   wraplength=440, justify='left').pack(anchor='w')
        self.label(panel, 'Use the same percentages for each TIFF in a folder.', style='Hint.TLabel').pack(anchor='w', pady=(3, 8))

        preview = tk.Canvas(panel, width=310, height=154, bg=WHITE, highlightthickness=0)
        preview.pack()
        preview.create_rectangle(10, 7, 300, 147, fill=BG, outline=EDGE)
        rectangle = preview.create_rectangle(10, 7, 300, 147, fill=ICE, outline=BLUE, width=2)
        entries = ttk.Frame(panel)
        entries.pack(pady=6)
        values = {}

        def refresh(*_):
            try:
                region = raw_crop.validate({key: value.get() for key, value in values.items()}) or raw_crop.FULL_FRAME
            except ValueError:
                preview.itemconfigure(rectangle, state='hidden')
                return
            preview.coords(rectangle, 10+2.9*region['left'], 7+1.4*region['top'],
                           10+2.9*region['right'], 7+1.4*region['bottom'])
            preview.itemconfigure(rectangle, state='normal')

        initial = self.crop_region or raw_crop.FULL_FRAME
        for column, key in enumerate(raw_crop.FULL_FRAME):
            value = tk.StringVar(value=f'{initial[key]:g}')
            values[key] = value
            ttk.Label(entries, text=f'{self.t(key.title())} (%)').grid(row=0, column=column, padx=5)
            ttk.Entry(entries, textvariable=value, width=8).grid(row=1, column=column, padx=5)
            value.trace_add('write', refresh)
        refresh()

        def centered(percent):
            margin = (100-percent)/2
            for key, value in values.items():
                value.set(f'{margin if key in ("left", "top") else 100-margin:g}')

        def apply():
            try:
                self.crop_region = raw_crop.validate({key: value.get() for key, value in values.items()})
            except ValueError as error:
                messagebox.showerror(self.t('Check settings'), self.t(str(error)), parent=dialog)
                return
            dialog.destroy()
            self.sync()

        shortcuts = ttk.Frame(panel)
        shortcuts.pack(pady=(0, 8))
        for percent in (100, 75, 50, 25):
            label = self.t('Full image' if percent == 100 else 'Centered {percent}%', percent=percent)
            ttk.Button(shortcuts, text=label, command=lambda p=percent: centered(p)).pack(side='left', padx=2)
        ttk.Button(panel, text=self.t('Apply'), command=apply).pack(side='right')
        ttk.Button(panel, text=self.t('Cancel'), command=dialog.destroy).pack(side='right', padx=5)
        dialog.bind('<Return>', lambda _event: apply())
        dialog.bind('<Escape>', lambda _event: dialog.destroy())

    def choose_fiji(self):
        path=filedialog.askdirectory(parent=self.root,title=self.t('Choose Fiji application folder'))
        if path:
            self.fiji.set(path)
            self.persist_fiji(report=True)

    def persist_fiji(self, report=False):
        if self.fiji.get().strip() == self.fiji_saved:
            return True
        try:
            self.fiji_saved=runner.save_fiji_path(self.fiji.get())
        except (OSError,ValueError) as error:
            self.detail.set(f'{self.t("Check Fiji path")} · {error}')
            if report:
                messagebox.showerror(self.t('Check Fiji path'),str(error),parent=self.root)
            return False
        self.fiji.set(self.fiji_saved)
        self.sync()
        self.detail.set(self.t('Fiji path saved.'))
        return True

    def import_localizations(self):
        path=filedialog.askopenfilename(parent=self.root,title=self.t('Import localizations…'),
                                        filetypes=[('CSV / HDF5','*.csv *.hdf5 *.h5')])
        if not path:
            return
        self.scope.set(self.t('Single file'))
        self.preset.set('ThunderSTORM' if Path(path).suffix.lower()=='.csv' else 'Picasso')
        for stage,variable in self.modules.items():
            variable.set(stage=='reconstruct')
        self.sync()
        self.source.set(path)

    def update_java_memory_preview(self):
        try:
            plan=java_memory.resolve(self.java_memory_percent.get())
        except ValueError:
            self.java_memory_preview.set(self.t('Enter 10–75%; heap is a per-JVM ceiling.'))
        except (OSError,RuntimeError):
            self.java_memory_preview.set(self.t('Physical RAM could not be detected.'))
        else:
            self.java_memory_preview.set(self.t('RAM {ram:.1f} GiB · Java max {heap:.1f} GiB',
                ram=plan['physical_memory_bytes']/2**30,heap=plan['max_heap_mib']/1024))

    def persist_java_memory(self, report=False):
        try:
            value=java_memory.validate_percent(self.java_memory_percent.get())
            if value == self.java_memory_saved:
                return True
            self.java_memory_saved=runner.save_java_memory_percent(value)
        except (OSError,ValueError) as error:
            self.detail.set(f'{self.t("Check Java memory")} · {error}')
            if report:
                messagebox.showerror(self.t('Check Java memory'),str(error),parent=self.root)
            return False
        self.java_memory_percent.set(parameters.display(self.java_memory_saved))
        self.sync()
        self.detail.set(self.t('Java memory setting saved.'))
        return True

    def edit_parameters(self, name):
        profile=self.profile
        language=1 if self.lang=='zh' else 0
        title=next((label for label,method in runner.METHODS.items() if method==name),name)
        dialog=tk.Toplevel(self.root)
        if name.endswith(' pre-drift'):
            title=self.t('{backend} pre-drift cleanup parameters',backend=name.removesuffix(' pre-drift'))
        elif name.endswith(' postfit'):
            title=self.t('{backend} post-drift refinement parameters',backend=name.removesuffix(' postfit'))
        elif name=='reconstruction':
            title=self.t('ThunderSTORM reconstruction')
        else:
            title=self.t('MorphoLibJ parameters') if name=='morphology' else self.t('{method} parameters',method=title)
        dialog.title(title)
        dialog.geometry('1020x720' if name=='ThunderSTORM' else '750x440')
        if name=='morphology':
            dialog.geometry('850x700')
        dialog.minsize(600,340)
        dialog.transient(self.root)
        dialog.grab_set()
        ttk.Label(dialog,text=parameters.FIXED[name][language],wraplength=570,justify='left',padding=10).pack(fill='x')
        frame=ttk.Frame(dialog,padding=(10,0))
        frame.pack(fill='both',expand=True)
        canvas=tk.Canvas(frame,bg=WHITE,highlightthickness=0)
        scroll=ttk.Scrollbar(frame,command=canvas.yview)
        scroll.pack(side='right',fill='y')
        canvas.pack(side='left',fill='both',expand=True)
        canvas.configure(yscrollcommand=scroll.set)
        panel=ttk.Frame(canvas)
        panel.columnconfigure(2,weight=1)
        window=canvas.create_window(0,0,window=panel,anchor='nw')
        panel.bind('<Configure>',lambda _event:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda event:canvas.itemconfigure(window,width=event.width))
        dialog.bind('<MouseWheel>',lambda event:canvas.yview_scroll(-int(event.delta/120),'units'))
        current=parameters.values(profile.config,name)
        defaults=parameters.values(self.audit_profile.config,name)
        shared={'camera_pixel':self.pixel,'render_pixel':self.render_pixel,
                'segment_frames':self.period,'nTimeBin':self.period}
        default_title='Native default' if name=='ThunderSTORM' else 'Default' if name in parameters.STAGE_DEFAULTS else 'Audit default'
        for index,label in enumerate(('Parameter','Unit','Value',default_title)):
            self.label(panel,label).grid(row=0,column=index,sticky='w',padx=5,pady=(0,4))
        fields={}
        field_rows={}
        default_labels={}
        for row,field in enumerate(parameters.FIELDS[name],1):
            if field.kind=='metrics':
                continue
            unit=field.unit.split(' / ')[-1 if language else 0]
            label_widget=self.label(panel,field.zh if language else field.en)
            label_widget.grid(row=row,column=0,sticky='w',padx=5,pady=3)
            unit_widget=self.label(panel,unit,style='Hint.TLabel')
            unit_widget.grid(row=row,column=1,sticky='w',padx=5,pady=3)
            value=shared[field.key].get() if field.key in shared else parameters.display(current.get(field.key))
            variable=tk.StringVar(value=value)
            fields[field.key]=variable
            if field.choices:
                choices=(('',)+field.choices) if field.optional else field.choices
                control=ttk.Combobox(panel,textvariable=variable,values=choices,state='readonly',width=43 if name=='ThunderSTORM' else 13)
            elif field.kind=='path':
                control=ttk.Frame(panel)
                ttk.Entry(control,textvariable=variable,width=22).pack(side='left',fill='x',expand=True)
                def choose_calibration(value=variable):
                    chosen=filedialog.askopenfilename(parent=dialog,title='ThunderSTORM calibration',filetypes=[('YAML','*.yaml *.yml'),('All files','*')])
                    if chosen:
                        value.set(chosen)
                ttk.Button(control,text=self.t('Browse'),command=choose_calibration).pack(side='right',padx=(5,0))
            else:
                control=ttk.Entry(panel,textvariable=variable,width=19)
            control.grid(row=row,column=2,sticky='ew',padx=5,pady=3)
            default=parameters.display(defaults.get(field.key)) or self.t('Not specified')
            default_widget=ttk.Label(panel,text=default,wraplength=144,style='Hint.TLabel')
            default_widget.grid(row=row,column=3,sticky='w',padx=5,pady=3)
            default_labels[field.key]=default_widget
            field_rows[field.key]=(label_widget,unit_widget,control,default_widget)

        if name=='ThunderSTORM':
            import thunderstorm_options as ts
            selections={key:fields[key].get() for key in ts.SELECTIONS}

            def refresh_ts(changed=None):
                if changed in ts.SELECTIONS:
                    selected=fields[changed].get()
                    before=selections[changed]
                    selections[changed]=selected
                    group=ts.SELECTIONS[changed]
                    for key in set().union(*(set(options) for options in group.values())):
                        fields[key].set(parameters.display(group[selected].get(key)))
                    if changed=='filter':
                        fields['threshold'].set(fields['threshold'].get().replace(ts.VARIABLES[before],ts.VARIABLES[selected]))
                    if changed=='estimator':
                        for key,value in ts.MFA.items():
                            fields[key].set(parameters.display(value))
                current_values={key:value.get() for key,value in fields.items()}
                active=ts.active_keys(current_values)
                analysis_keys={f.key for f in parameters.TS_ANALYSIS}
                native_defaults=ts.defaults({key:fields[key].get() for key in ts.SELECTIONS})
                for key,widgets in field_rows.items():
                    for widget in widgets:
                        widget.grid() if key not in analysis_keys or key in active else widget.grid_remove()
                    if key in analysis_keys:
                        default_labels[key].configure(text=parameters.display(native_defaults.get(key)) or '—')
                canvas.configure(scrollregion=canvas.bbox('all'))

            for key in ts.SELECTIONS:
                fields[key].trace_add('write',lambda *_args,selected=key:refresh_ts(selected))
            for key in ('mfaenabled','fixed_intensity','threed','dxforce','dzforce'):
                fields[key].trace_add('write',lambda *_args:refresh_ts())
            refresh_ts()
            note=('Menus use the native ThunderSTORM names. Only parameters for the selected methods are sent. '
                  'Localization runs in batch mode. Use the separate reconstruction stage to save a reconstruction TIFF.' if not language else
                  '菜单使用 ThunderSTORM 原版名称，只传递所选方法的参数。定位以批处理运行；如需保存重建 TIFF，请使用独立的重建模块。')
            ttk.Label(panel,text=note,wraplength=880,justify='left').grid(
                row=len(parameters.FIELDS[name])+1,column=0,columnspan=4,sticky='ew',padx=5,pady=10)

        metric_vars={}
        if name=='morphology':
            row=len(parameters.FIELDS[name])+1
            note=('ObjectLabel and LocalizationCount are always saved. Counts use the rows entering quantification. '
                  'Each merged or linked row counts once.' if not language else
                  '始终保存 ObjectLabel 和 LocalizationCount。计数基于进入定量的定位表，每条合并或连接后的记录计一次。')
            ttk.Label(panel,text=note,wraplength=720,justify='left').grid(
                row=row,column=0,columnspan=4,sticky='ew',padx=5,pady=(12,5))
            shortcuts=ttk.Frame(panel)
            shortcuts.grid(row=row+1,column=0,columnspan=4,sticky='w',padx=5,pady=(0,5))

            def select_metrics(keys):
                for key,variable in metric_vars.items():
                    variable.set(key in keys)

            for label,keys in (
                    ('全部指标' if language else 'All metrics', [item['key'] for item in parameters.METRICS]),
                    ('审计默认指标' if language else 'Audit metrics', parameters.METRIC_DEFAULTS),
                    ('只输出定位计数' if language else 'Counts only', [])):
                ttk.Button(shortcuts,text=label,command=lambda selected=keys:select_metrics(selected)).pack(side='left',padx=(0,6))
            ttk.Label(panel,text='测量指标' if language else 'Measurement').grid(
                row=row+2,column=0,columnspan=2,sticky='w',padx=5,pady=(5,2))
            self.label(panel,'Unit').grid(row=row+2,column=2,sticky='w',padx=5)
            self.label(panel,'Audit default').grid(row=row+2,column=3,sticky='w',padx=5)
            for index,item in enumerate(parameters.METRICS,row+3):
                variable=tk.BooleanVar(value=item['key'] in current['metrics'])
                metric_vars[item['key']]=variable
                ttk.Checkbutton(panel,text=item['zh' if language else 'en'],variable=variable).grid(
                    row=index,column=0,columnspan=2,sticky='w',padx=5,pady=3)
                ttk.Label(panel,text=item['unit'],style='Hint.TLabel').grid(row=index,column=2,sticky='w',padx=5)
                ttk.Label(panel,text=('选中' if language else 'Selected') if item['default']=='1' else '—',
                          style='Hint.TLabel').grid(row=index,column=3,sticky='w',padx=5)

        def apply():
            edits={key:variable.get() for key,variable in fields.items()}
            if name=='morphology':
                edits['metrics']=[key for key,variable in metric_vars.items() if variable.get()]
            try:
                candidate=deepcopy(profile.config)
                parameters.set_values(candidate,name,edits)
            except ValueError as error:
                messagebox.showerror(self.t('Check settings'),str(error),parent=dialog)
                return
            self.parameter_edits[parameters.section_key(name,profile.backend)]=edits
            for key,var in shared.items():
                if key in edits:
                    var.set(edits[key])
            dialog.destroy()
            self.sync()

        actions=ttk.Frame(dialog,padding=10)
        actions.pack(fill='x')
        ttk.Button(actions,text=self.t('Apply'),command=apply).pack(side='right')
        ttk.Button(actions,text=self.t('Cancel'),command=dialog.destroy).pack(side='right',padx=(0,6))
        if name!='ThunderSTORM':
            dialog.bind('<Return>',lambda _e:apply())
        dialog.bind('<Escape>',lambda _e:dialog.destroy())

    def restore_audit(self):
        self.parameter_edits.clear()
        self.crop_region = None
        self.skip_frames.set('0')
        self.file_timeout.set('0')
        self.continue_errors.set(False)
        self.skip_completed.set(True)
        self.java_memory_percent.set('50')
        self.camera_reference = None
        self.sync(reset=True)
        self.detail.set(self.t('Audit parameters restored.'))

    def import_preset(self, path=None):
        if path is None:
            path=filedialog.askopenfilename(parent=self.root,title=self.t('Import preset…'),filetypes=[('JSON','*.json')])
        if not path:
            return
        try:
            profile,modules=parameters.import_preset(Path(path),self.preset.get())
        except (OSError,ValueError) as error:
            messagebox.showerror(self.t('Preset import failed'),str(error),parent=self.root)
            return
        panels=(profile.backend,profile.method,'morphology') if profile.mode=='raw' else (profile.method,'morphology')
        panels=(*panels,f'{profile.backend} pre-drift',f'{profile.backend} postfit','reconstruction')
        for name in panels:
            self.parameter_edits[parameters.section_key(name,profile.backend)]=parameters.values(profile.config,name)
        for module,variable in self.modules.items():
            variable.set(module in modules)
        self.backend.set(profile.backend)
        self.preset.set(profile.backend)
        self.method.set(next(label for label,method in runner.METHODS.items() if method==profile.method))
        self.crop_region = profile.config.get('raw_crop')
        self.skip_frames.set(str(profile.config.get('raw_skip_frames',0)))
        self.file_timeout.set(parameters.display(profile.config.get('file_timeout_minutes',0)))
        self.continue_errors.set(profile.config.get('continue_on_error',False))
        self.skip_completed.set(profile.config.get('folder_skip_completed',True))
        self.java_memory_percent.set(parameters.display(profile.config.get('java_memory_percent',50)))
        self.camera_reference = profile.config.get('camera_reference')
        self.sync(reset=True)
        self.pixel.set(parameters.display(profile.config['input']['pixel_size_nm']))
        self.detail.set(self.t('Preset imported: {name}',name=Path(path).name))

    def save_preset(self):
        self.sync()
        if self.profile is None:
            return
        try:
            config=parameters.export_preset(self.profile,self.selected(),self.pixel.get(),self.period.get(),self.render_pixel.get())
        except ValueError as error:
            messagebox.showerror(self.t('Preset save failed'),str(error),parent=self.root)
            return
        path=filedialog.asksaveasfilename(parent=self.root,title=self.t('Save preset as…'),defaultextension='.json',
                                          initialfile=f'{self.profile.backend.lower()}-{self.profile.method}.json',filetypes=[('JSON','*.json')])
        if path:
            try:
                runner.save_json(Path(path),config)
            except OSError as error:
                messagebox.showerror(self.t('Preset save failed'),str(error),parent=self.root)
            else:
                self.detail.set(self.t('Preset saved: {name}',name=Path(path).name))

    def start(self):
        if self.running:
            return
        self.sync()
        if self.profile is None:
            return
        if not self.persist_fiji(report=True) or not self.persist_java_memory(report=True) or self.profile is None:
            return
        try:
            engine='B Python' if self.version.get()=='B' else f'A {self.a_entry.get()}'
            self.job=runner.make_job(self.profile,engine,self.source.get(),self.folder_mode(),self.selected(),self.output.get(),
                                     self.pixel.get(),self.period.get(),None,self.render_pixel.get())
            self.job_preset=parameters.portable_preset(self.job.config,self.job.modules)
        except (OSError,ValueError) as error:
            self.phase.set(self.t('Check settings')); self.detail.set(str(error)); return
        self.running=True; self.current=None; self.done=self.total=0; self.started=monotonic(); self.file_started=None
        self.file_time_text.set('')
        self.update_elapsed()
        self.cancel.clear()
        self.stop_button.state(['!disabled'])
        self.offsets.clear(); self.phase.set(self.t('Preparing inputs')); self.detail.set(engine)
        self.result_path.set(str(self.job.output)); self.progress.configure(maximum=1,value=0)
        self.open_job.state(['disabled']); self.open_file.state(['disabled'])
        for control in self.controls:
            control.state(['disabled'])
        self.log.configure(state='normal'); self.log.delete('1.0','end'); self.log.configure(state='disabled')
        Thread(target=runner.run,args=(self.job,lambda k,v:self.queue.put((k,v)),self.cancel),daemon=True).start()

    def append(self,text):
        self.log.configure(state='normal'); self.log.insert('end',text)
        line=int(self.log.index('end-1c').split('.')[0])
        if line>2500:
            self.log.delete('1.0',f'{line-2000}.0')
        self.log.see('end'); self.log.configure(state='disabled')

    def tail(self):
        if self.current is None or self.reused_current:
            return
        files=[self.current/n for n in ('localization.log','localized.thunderstorm.log','morpholibj.log',
                                       'pre-drift-settings.log','postfit-settings.log','reconstruction-settings.log',
                                       'pre-drift-processing.log','postfit-processing.log',
                                       'pre-drift-worker.log','postfit-worker.log','reconstruct-worker.log','crop-coordinates.log')]
        files.extend((self.current/'drift-author').glob('*/matlab.log'))
        for path in files:
            try:
                with path.open('rb') as file:
                    file.seek(self.offsets.get(path,0)); data=file.read(16384)
                    if data:
                        self.offsets[path]=file.tell(); self.append(f'[{path.name}] {data.decode("utf-8",errors="replace")}')
            except OSError:
                pass

    def handle(self,event,value):
        if event=='batch_start':
            self.total=value; self.progress.configure(maximum=value); self.open_job.state(['!disabled'])
            self.update_elapsed()
        elif event=='file':
            index,total,name,self.current=value
            self.reused_current=False
            self.file_started=monotonic()
            self.phase.set(self.t('Checking file')); self.detail.set(self.t('File {index}/{total} · {name}',index=index,total=total,name=name))
            self.append(f'\n[{index}/{total}] {name}\n'); self.open_file.state(['!disabled'])
        elif event=='inspection':
            skipped=getattr(self.job,'config',{}).get('raw_skip_frames',0)
            if skipped:
                self.append(self.t('Retained input: {frames:,} frames · original frames {first:,}–{last:,}.',
                                   frames=value,first=skipped+1,last=value+skipped)+'\n')
            else:
                self.append(self.t('Input frame range ends at {frames:,}.',frames=value)+'\n')
            if self.modules['localize'].get() and self.modules['drift'].get():
                self.append(self.t('Drift checks use the retained timeline and the localized frames.' if skipped
                                   else 'Use the full stack for the initial frame check.')+'\n')
        elif event=='crop':
            height, width = value['cropped_shape_yx']
            left, top, _, _ = value['bounds_xyxy_px']
            self.append(self.t('Cropped {frames:,} frames to {width} × {height} px · original XY origin ({left}, {top}) px',
                               frames=value['frames'], width=width, height=height, left=left, top=top)+'\n')
        elif event=='stage' and not self.cancel.is_set():
            self.phase.set(self.t(STAGE_TEXT[value]))
        elif event=='reuse':
            self.current=Path(value['output'])
            self.reused_current=True
            self.phase.set(self.t('Skipped completed file'))
            self.detail.set(self.t('Reused completed results: {path}',path=self.current))
            self.append(self.t('Reused completed results: {path}',path=self.current)+'\n')
        elif event=='resume_hash':
            self.append(self.t('Verifying saved input checksum: {name} ({gib:.2f} GiB); analysis is not being repeated.',
                               name=Path(value['source']).name,gib=value['bytes']/1024**3)+'\n')
        elif event=='progress' and not self.cancel.is_set():
            from drift_progress import describe
            self.detail.set(describe(value,self.lang))
        elif event=='log':
            self.append(value)
        elif event=='file_done':
            self.tail(); self.done+=1; self.progress.configure(value=self.done)
            self.update_elapsed()
            elapsed=value.get('elapsed_seconds')
            if elapsed is None and self.file_started is not None:
                elapsed=monotonic()-self.file_started
            if elapsed is not None:
                self.file_time_text.set(self.t('Current file · {time} elapsed',time=self.elapsed(elapsed)))
            self.file_started=None
            if value['status']=='cancelled':
                self.append(self.t('Cancelled')+'\n')
            elif value['status']=='timed_out':
                self.append(f'{self.t("Timed out; skipped")} · {value.get("error", "")}\n')
            elif value['status']=='failed':
                self.append(f'{self.t("Failed")} · {value["error"]}\n')
            elif value['status']=='skipped_complete':
                self.append(self.t('Skipped completed file')+'\n')
            else:
                self.append(self.t('{n:,} localizations',n=value['localizations'])+'\n')
        elif event in ('complete','error'):
            self.running=False
            self.update_elapsed()
            self.stop_button.state(['disabled'])
            for widget in self.controls:
                widget.state(['!disabled'])
            self.sync()
            if event=='error':
                self.phase.set(self.t('Failed')); self.detail.set(str(value)[:240]); self.append(str(value)+'\n')
            elif value['status']=='cancelled':
                self.phase.set(self.t('Cancelled'))
                self.detail.set(self.t('{ok} completed · {skipped} reused · {bad} failed · {timeouts} timed out · {pending} stopped or unstarted',
                                       ok=value['completed'],skipped=value.get('skipped',0),bad=value['failed'],timeouts=value.get('timed_out',0),pending=value['cancelled']+value['unstarted']))
            else:
                status = ('Stopped on error' if value['status']=='stopped_on_error' else
                          'Complete' if not (value['failed'] or value.get('timed_out',0)) else 'Completed with failures')
                self.phase.set(self.t(status))
                if value.get('unstarted',0):
                    self.detail.set(self.t('{ok} completed · {skipped} reused · {bad} failed · {timeouts} timed out · {pending} unstarted',
                                           ok=value['completed'],skipped=value.get('skipped',0),bad=value['failed'],timeouts=value.get('timed_out',0),pending=value['unstarted']))
                else:
                    self.detail.set(self.t('{ok} completed · {skipped} reused · {bad} failed · {timeouts} timed out',ok=value['completed'],skipped=value.get('skipped',0),bad=value['failed'],timeouts=value.get('timed_out',0)))
                if (value['completed'] or value.get('skipped',0)) and not self.exit_pending and messagebox.askyesno(self.t('Save last parameters?'),
                        self.t('Save this run’s settings as the last-used preset?'),parent=self.root):
                    try:
                        self.last_preset.parent.mkdir(parents=True,exist_ok=True)
                        runner.save_json(self.last_preset,self.job_preset)
                        self.last_button.state(['!disabled'])
                        self.append(self.t('Last parameters saved.')+'\n')
                    except OSError as error:
                        messagebox.showerror(self.t('Preset save failed'),str(error),parent=self.root)
            if self.exit_pending:
                self.root.after_idle(self.close)

    @staticmethod
    def elapsed(seconds):
        seconds=max(0,int(seconds))
        return f'{seconds//60}:{seconds%60:02d}'

    def update_elapsed(self):
        if self.started:
            self.count_text.set(self.t('{done}/{total} files processed · {time} elapsed',done=self.done,total=self.total,time=self.elapsed(monotonic()-self.started)))

    def poll(self):
        try:
            for _ in range(100):
                self.handle(*self.queue.get_nowait())
        except Empty:
            pass
        if self.running:
            self.update_elapsed()
            if self.file_started is not None:
                self.file_time_text.set(self.t('Current file · {time} elapsed',time=self.elapsed(monotonic()-self.file_started)))
            self.tail()
        self.poll_token=self.root.after(350,self.poll)

    def open_path(self,path):
        try:
            os.startfile(path)
        except OSError as error:
            messagebox.showerror(self.t('Failed'),str(error),parent=self.root)

    def stop(self):
        self.cancel.set()
        self.stop_button.state(['disabled'])
        self.phase.set(self.t('Stopping'))

    def close(self):
        if self.running:
            if messagebox.askyesno(self.t('Stop and exit?'),self.t('Stop this run and close the workspace?'),parent=self.root):
                self.exit_pending=True
                self.stop()
        else:
            self.root.after_cancel(self.poll_token)
            self.root.destroy()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--lang',choices=('zh','en'),default='zh')
    args=parser.parse_args()
    root=tk.Tk()
    Workspace(root,args.lang)
    root.mainloop()


if __name__=='__main__':
    main()
