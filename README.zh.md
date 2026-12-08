# MorSTORM 双版本工作台

[English](README.md) · [完整安装说明](docs/INSTALL.md) · [验证范围](docs/VALIDATION.md) · [发布核对](docs/RELEASE.md)

MorSTORM 覆盖定位、漂移前清理、漂移校正、漂移后精修、重建和形态分析。界面顶部切换 A/B，提供中英文入口、模块单跑与串行、单文件和文件夹模式。ThunderSTORM 与 Picasso 都可以从 TIFF 独立定位，形态分析统一调用 Fiji 的 MorphoLibJ。

ThunderSTORM 的方法改为原版名称的下拉菜单，并显示所选方法对应的参数。在 **处理范围** 旁填写 **跳过开头帧数**，可在定位及相机参考估计前排除采集开头的指定帧数。设置随 A/B 共用预设保存，定位表和漂移表保留原始帧号。[下拉菜单与跳帧说明](docs/THUNDERSTORM_CONTROLS.md)

![MorSTORM 中文工作台](docs/images/workspace-zh.png)

选择 ThunderSTORM 后，可用 **预估 offset / photons2adu…** 根据当前 raw 数据预估这两个参数，采用噪声等效计数尺度。其余四个相机字段用于编码这一等效模型，不是分别预估的物理标定值。程序识别饱和区域，给出统计区间和独立帧对验证结果，并可应用到 A/B 共用配置及保存预设。[数据驱动相机参考](docs/CAMERA_REFERENCE.md)

在形态分析旁打开 **指标与参数…**，可选择 MorphoLibJ 的 18 组二维测量指标。定量表保留每个 Object 的定位数量，明细表对应到具体帧、坐标和原定位字段。结果目录自动保存参数报告、JSON 快照和可重新导入的预设。[指标、定位关联和参数记录](docs/MEASUREMENTS.md)

| 能力 | A 版 | B 版 |
| --- | --- | --- |
| 入口 | MATLAB 或 Python | 独立 Python |
| MeanShift | 从原作者安装固定版本 | 内置已验证的 Python 移植 |
| NP-Cloud / RR-NP Cloud / AIM | 从原作者安装固定版本 | 可导入已有本地 B 包中的对应模块 |
| 形态分析 | 单独安装 Fiji/MorphoLibJ | 同一 Fiji/MorphoLibJ |

在仓库根目录用 PowerShell 运行以下命令，可以在无 MATLAB、无 Fiji 的情况下验证 B 版 MeanShift 和合成数据输出。

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints-py310.txt ./MorSTORM-B ./MorSTORM-dual
.\.venv\Scripts\morstorm-b.exe MorSTORM-B/examples/drift-only.json
```

GUI 使用 `Start-Chinese.cmd` 或 `Start-English.cmd`。先按[安装说明](docs/INSTALL.md)设置所需依赖。配置保存在本地忽略文件 `settings.local.json`。处理新的采集文件时，请核实标定和分段。公开候选包的示例为合成数据，B 版本地提供器的导入办法见 [LOCAL_PROVIDERS.md](docs/LOCAL_PROVIDERS.md)。

各模块旁的 **高级参数…** 打开当前算法的面板，可以看到单位、当前值、实测预设值和固定设置。实测预设未填写的项目会显示后端默认值或「未指定」。用 **另存预设…** 保存所选模块和参数，或用 **导入预设…** 载入自己保存的 JSON、仓库里的模板及兼容的 `run-config.json`。A/B 切换时共用这些设置。输入数据和软件路径在运行的电脑上另行选择。**恢复审计参数** 一键清除自定义编辑，并恢复当前流程的实测配置。

在顶部输入或浏览选择 **Fiji 路径**，工作台会自动保存。点 **导入定位表…** 选择 ThunderSTORM CSV 或 Picasso HDF5，可以直接用原版 ThunderSTORM 生成二维重建 TIFF。**漂移前清理** 与 **漂移后精修** 分别提供独立的 ThunderSTORM 质量过滤、同帧去重、密度过滤和合并参数，或 Picasso 光子数／定位精度过滤和原版 Link 参数。两个阶段默认关闭；旧预设中的 `postfit` 仍在漂移后运行。ThunderSTORM 合并如需重算定位不确定度，表中须有 `sigma` 以及光子单位的 `intensity` 和 `bkgstd`。Picasso 后处理需要 HDF5 和同名 YAML。

漂移前会检查已有的拟合强度、宽度和定位不确定度字段。非有限值或非正数会使该文件失败，并在 `fitting-quality.json` 保存问题计数，不会静默删除定位；没有这些质量字段的纯坐标表仍可使用。请显式设置漂移前质量过滤，或排除已确认异常的开头帧。B 版 MeanShift 减少临时内存分配并保持数值结果，新增配对准备、迭代和精度计算进度。

用时显示旁的 **每文件超时（分钟）** 默认 `0`，表示关闭。超时文件记录为 `timed_out`，保留已有结果和诊断，文件夹模式始终继续下一个文件。计时覆盖每个文件的预检、裁剪和后端运行；父进程若阻塞在操作系统读写中，只能在下一检查点响应，并非硬实时限制。

超时旁的 **报错后跳过并继续** 默认不勾选：普通错误会停止批次并标记 `stopped_on_error`，其余文件为未开始；勾选后记录失败原因并继续下一个文件。超时始终跳过并继续，不受此选项影响。**中止** 会取消整个批次，**退出** 可中止后关闭。批处理报告记录各文件状态；有完成的文件时，工作台会询问是否保存本次参数，下次可点 **载入上次参数**。[详细操作](docs/INSTALL.md#start-the-desktop-workspace)

文件夹模式默认勾选用时区域旁的 **跳过已完成文件（文件夹）**。选择相同的输入文件夹和 **结果父目录**，程序会复用输入、引擎、模块及科学参数一致且产物完整的成功结果；失败、中断及未处理文件会从该文件开头重新运行。取消勾选可全部重算，单文件模式始终新建任务。新报告单独统计复用数量，并链接原结果目录。[文件夹续跑与验证](docs/INSTALL.md#resume-folder-processing)

勾选 **定位 TIFF 堆栈** 后，可在输入栏点 **按比例裁剪…**，选择居中保留 75%、50% 或 25% 的宽和高，也可自定义四条边的百分比。所有帧使用同一 XY 区域，文件夹模式按各 TIFF 的尺寸计算。结果目录保留裁剪后的 `raw-cropped.tif`，定位坐标以原图为基准。裁剪比例可随预设保存。
