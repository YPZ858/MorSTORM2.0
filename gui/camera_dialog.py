"""Bilingual camera-reference workbench for the selected raw TIFF."""
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

import numpy as np

import camera_reference
import parameters
import runner
import raw_crop


class CameraReferenceDialog:
    def __init__(self, workspace):
        self.workspace = workspace
        self.zh = workspace.lang=='zh'
        self.window = tk.Toplevel(workspace.root)
        self.window.title(self.text('Estimate offset and photons2adu','预估 offset 和 photons2adu'))
        self.window.geometry('900x740')
        self.window.minsize(720,600)
        self.window.transient(workspace.root)
        self.window.grab_set()
        self.window.protocol('WM_DELETE_WINDOW',self.close)
        self.source = tk.StringVar(value=workspace.source.get() if not workspace.folder_mode() else '')
        self.pairs = tk.StringVar(value='48')
        self.size = tk.StringVar(value='128')
        self.cutoff = tk.StringVar(value='.45')
        self.status = tk.StringVar(value=self.text('Choose a raw stack to estimate offset and photons2adu.','选择 raw 堆栈，预估 offset 和 photons2adu。'))
        self.queue = Queue()
        self.cancel = Event()
        self.running = self.closing = False
        self.report = self.points = self.folder = None
        panel = ttk.Frame(self.window,padding=12)
        panel.pack(fill='both',expand=True)
        panel.columnconfigure(1,weight=1)
        panel.rowconfigure(5,weight=1)
        ttk.Label(panel,text=self.text('Raw TIFF','Raw TIFF')).grid(row=0,column=0,sticky='w',padx=(0,8))
        ttk.Entry(panel,textvariable=self.source).grid(row=0,column=1,sticky='ew')
        self.browse = ttk.Button(panel,text=self.text('Browse','浏览'),command=self.choose)
        self.browse.grid(row=0,column=2,padx=(6,0))
        options = ttk.Frame(panel)
        options.grid(row=1,column=0,columnspan=3,sticky='w',pady=8)
        for label,variable in ((self.text('Frame pairs','抽样帧对'),self.pairs),
                               (self.text('Tile side (px)','分块边长（px）'),self.size),
                               (self.text('Cutoff (cycles/px)','高频阈值（周期/px）'),self.cutoff)):
            ttk.Label(options,text=label).pack(side='left',padx=(0,5))
            ttk.Entry(options,textvariable=variable,width=7).pack(side='left',padx=(0,14))
        note = self.text(
            'Estimated from the data: offset (ADU) and photons2adu (effective counts/ADU). The current crop is used and clipped tiles are excluded. EM, readout-noise and quantum-efficiency fields use the effective-count model settings. Independent calibration establishes the physical camera settings.',
            '根据数据预估 offset（ADU）和 photons2adu（有效计数/ADU）。按当前裁剪范围分析，并排除饱和分块。EM、读出噪声及量子效率字段采用等效计数模型设置。物理相机参数由独立标定确定。')
        note_label=ttk.Label(panel,text=note,wraplength=840,justify='left')
        note_label.grid(row=2,column=0,columnspan=3,sticky='ew',pady=(0,8))
        status_label=ttk.Label(panel,textvariable=self.status,wraplength=840)
        status_label.grid(row=3,column=0,columnspan=3,sticky='ew')
        def resize_notes(event):
            note_label.configure(wraplength=max(500,event.width-28))
            status_label.configure(wraplength=max(500,event.width-28))
        panel.bind('<Configure>',resize_notes)
        self.plot = tk.Canvas(panel,height=190,background='white',highlightthickness=0)
        self.plot.grid(row=4,column=0,columnspan=3,sticky='ew',pady=8)
        self.plot.bind('<Configure>',lambda _event:self.draw())
        self.results = tk.Text(panel,height=12,wrap='word',font=('Consolas',10),state='disabled')
        self.results.grid(row=5,column=0,columnspan=3,sticky='nsew')
        actions = ttk.Frame(panel)
        actions.grid(row=6,column=0,columnspan=3,sticky='ew',pady=(10,0))
        self.estimate = ttk.Button(actions,text=self.text('Estimate offset + photons2adu','预估 offset + photons2adu'),command=self.start)
        self.estimate.pack(side='left')
        self.stop = ttk.Button(actions,text=self.text('Stop','中止'),command=self.cancel.set,state='disabled')
        self.stop.pack(side='left',padx=6)
        self.apply = ttk.Button(actions,text=self.text('Apply to ThunderSTORM','应用到 ThunderSTORM'),command=self.apply_reference,state='disabled')
        self.apply.pack(side='right')
        ttk.Button(actions,text=self.text('Close','关闭'),command=self.close).pack(side='right',padx=6)
        self.poll_token = self.window.after(100,self.poll)

    def text(self,en,zh):
        return zh if self.zh else en

    def choose(self):
        path = filedialog.askopenfilename(parent=self.window,filetypes=[('TIFF','*.tif *.tiff')])
        if path:
            self.source.set(path)

    def start(self):
        if self.running:
            return
        try:
            source = Path(self.source.get()).expanduser().resolve()
            if not source.is_file():
                raise ValueError(self.text('Select an existing raw TIFF.','请选择可读取的 raw TIFF。'))
            pairs = int(self.pairs.get())
            size = int(self.size.get())
            cutoff = float(self.cutoff.get())
            parent = Path(self.workspace.output.get()).expanduser().resolve()
            crop = deepcopy(self.workspace.crop_region)
            skipped = raw_crop.validate_skip(self.workspace.skip_frames.get())
            current_fields = parameters.values(self.workspace.profile.config,'ThunderSTORM')
        except (OSError,ValueError) as error:
            messagebox.showerror(self.text('Check settings','检查设置'),str(error),parent=self.window)
            return
        self.running = True
        self.cancel.clear()
        self.estimate.state(['disabled'])
        self.browse.state(['disabled'])
        self.apply.state(['disabled'])
        self.stop.state(['!disabled'])
        self.report = self.points = None
        self.draw()
        self.status.set(self.text('Estimating offset and photons2adu from sampled frame pairs…','正在根据抽样帧对预估 offset 和 photons2adu…'))

        def worker():
            try:
                report,points = camera_reference.analyze(
                    source,pairs=pairs,tile_size=size,cutoff=cutoff,region=crop,skip_frames=skipped,
                    cancelled=self.cancel.is_set,notify=lambda value:self.queue.put(('progress',value)))
                camera_reference.check_cancel(self.cancel.is_set)
                comparison = camera_reference.compare_current_settings(points,current_fields)
                if comparison:
                    report['current_settings_comparison'] = comparison
                folder = parent/('camera-reference-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:6])
                folder.parent.mkdir(parents=True,exist_ok=True)
                camera_reference.save_report(folder,report,points)
                self.queue.put(('complete',(report,points,folder)))
            except Exception as error:
                self.queue.put(('error',str(error)))
        Thread(target=worker,daemon=True).start()

    def poll(self):
        try:
            while True:
                kind,value = self.queue.get_nowait()
                if kind=='progress':
                    self.status.set(value.replace('Pair','帧对').replace('usable tiles','可用分块') if self.zh else value)
                else:
                    self.running = False
                    self.estimate.state(['!disabled'])
                    self.browse.state(['!disabled'])
                    self.stop.state(['disabled'])
                    if self.closing:
                        self.close()
                        return
                    if kind=='error':
                        self.status.set(value)
                    else:
                        self.report,self.points,self.folder = value
                        self.show_result()
        except Empty:
            pass
        self.poll_token = self.window.after(100,self.poll)

    def show_result(self):
        fit = self.report['fit']
        interval = fit['confidence_95']
        bounds = (lambda name: f' [{interval[name][0]:.5g}, {interval[name][1]:.5g}]') if interval else (lambda name:'')
        lines = [
            self.text('Estimated values · noise-equivalent scale','预估结果 · 噪声等效尺度'),
            f'offset = {fit["effective_offset_adu"]:.6g} ADU'+bounds('effective_offset_adu'),
            f'photons2adu = {fit["effective_counts_per_adu"]:.6g} '+self.text('effective counts/ADU','有效计数/ADU')+bounds('effective_counts_per_adu'),
            self.text('Intervals are pair-bootstrap 95% intervals.','方括号为按帧对重采样得到的 95% 区间。'),
            '',
            self.text('Model settings · effective-count encoding','模型设置 · 有效计数编码'),
            'isemgain = false, gainEM = 1, readoutnoise = 0, quantumEfficiency = 1',
            '',
            'R² = '+(f'{fit["r_squared"]:.5g}' if fit['r_squared'] is not None else '—'),
            self.text('Held-out median relative error','独立帧对的中位相对误差')+
                (f' = {100*fit["holdout_relative_residual"]:.3g}%' if fit['holdout_relative_residual'] is not None else ' = —'),
            self.text('Fraction at clipping ceiling','满量程像素比例')+
                f' = {100*self.report["intensity"]["sample_fraction_at_ceiling"]:.3g}%',
            self.text('The pixel size stays user-supplied. Localization intensities use effective-count units.',
                      '像素大小沿用用户设置。定位强度以有效计数为单位。'),
            '',str(self.folder)]
        lines.extend(self.report['issues'])
        comparison = self.report.get('current_settings_comparison')
        if comparison:
            lines.append(self.text('Current settings held-out variance error','当前设置在独立帧对上的方差误差')+
                         f' = {100*comparison["holdout_median_relative_variance_error"]:.3g}%')
        self.results.configure(state='normal')
        self.results.delete('1.0','end')
        self.results.insert('1.0','\n'.join(lines))
        self.results.configure(state='disabled')
        supported = self.report['status']=='reference_supported'
        self.status.set(self.text('Reference supported by the sampled data.','抽样数据支持此参考配置。') if supported
                        else self.text('Review the diagnostics and adjust sampling before applying.','请查阅诊断，调整抽样后再应用。'))
        self.apply.state(['!disabled'] if supported else ['disabled'])
        self.draw()

    def draw(self):
        self.plot.delete('all')
        if self.points is None:
            return
        width,height = max(self.plot.winfo_width(),200),max(self.plot.winfo_height(),120)
        x,y = self.points[:,4],self.points[:,-1]
        xmin,xmax = float(x.min()),float(x.max())
        ymin,ymax = min(0,float(y.min())),float(y.max())
        sx = (width-80)/max(xmax-xmin,1e-12)
        sy = (height-46)/max(ymax-ymin,1e-12)
        px = lambda value:55+(value-xmin)*sx
        py = lambda value:height-28-(value-ymin)*sy
        self.plot.create_line(55,12,55,height-28,width-15,height-28,fill='#475569')
        for index in np.linspace(0,len(x)-1,min(len(x),600),dtype=int):
            self.plot.create_oval(px(x[index])-1,py(y[index])-1,px(x[index])+1,py(y[index])+1,fill='#2183a6',outline='')
        a,b = self.report['fit']['slope_adu'],self.report['fit']['intercept_adu2']
        self.plot.create_line(px(xmin),py(a*xmin+b),px(xmax),py(a*xmax+b),fill='#c24a32',width=2)
        self.plot.create_text(width/2,height-8,text=self.text('Weighted mean (ADU)','加权平均亮度（ADU）'))
        self.plot.create_text(8,12,anchor='nw',text=self.text('Variance','方差'))

    def apply_reference(self):
        if self.report is None or self.running or self.report['status']!='reference_supported':
            return
        try:
            profile = self.workspace.profile
            fields = parameters.values(profile.config,'ThunderSTORM')
            fields.update(self.report['thunderstorm_reference'])
            candidate = deepcopy(profile.config)
            parameters.set_values(candidate,'ThunderSTORM',fields)
            candidate['camera_reference'] = camera_reference.reference_record(self.report)
            preset_profile = runner.Profile(profile.mode,profile.backend,profile.method,candidate)
            preset = parameters.export_preset(preset_profile,self.workspace.selected(),self.workspace.pixel.get(),
                                               self.workspace.period.get(),self.workspace.render_pixel.get())
            runner.save_json(self.folder/'thunderstorm-reference-preset.json',preset)
        except (OSError,ValueError) as error:
            messagebox.showerror(self.text('Check settings','检查设置'),str(error),parent=self.window)
            return
        self.workspace.parameter_edits[parameters.section_key('ThunderSTORM',profile.backend)] = fields
        self.workspace.camera_reference = candidate['camera_reference']
        self.workspace.sync()
        self.workspace.detail.set(self.text('Estimated offset and photons2adu applied with effective-count model settings.',
                                            '已应用 offset、photons2adu 预估值及等效计数模型设置。'))
        self.close()

    def close(self):
        if self.running:
            self.closing = True
            self.cancel.set()
            self.status.set(self.text('Stopping analysis…','正在中止分析…'))
            return
        self.window.after_cancel(self.poll_token)
        self.window.destroy()
