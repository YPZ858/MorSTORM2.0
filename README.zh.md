# MorSTORM 双版本工作台

[English](README.md) · [完整安装说明](docs/INSTALL.md) · [验证范围](docs/VALIDATION.md) · [发布核对](docs/RELEASE.md)

MorSTORM 支持定位、漂移校正和形态分析三个模块。界面顶部切换 A/B，提供中英文入口、模块单跑与串行、单文件和文件夹模式。ThunderSTORM 与 Picasso 都可以从 TIFF 独立定位，形态分析统一调用 Fiji 的 MorphoLibJ。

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

在顶部输入或浏览选择 **Fiji 路径**，工作台会自动保存。点 **导入定位表…** 选择 ThunderSTORM CSV 或 Picasso HDF5，可以直接用原版 ThunderSTORM 生成二维重建 TIFF。使用 **定位后处理** 可在原始定位或漂移校正之后运行 ThunderSTORM 质量过滤、同帧去重、密度过滤和合并，或运行 Picasso 光子数／定位精度过滤和原版 Link。ThunderSTORM 合并如需重算定位不确定度，表中须有 `sigma` 以及光子单位的 `intensity` 和 `bkgstd`。Picasso 后处理需要 HDF5 和同名 YAML。

用 **中止** 停止当前任务，或用 **退出** 中止后关闭。结果目录的批处理报告会标明每个文件的状态。任务有完成的文件时，工作台会询问是否保存本次参数，下次可点 **载入上次参数**。 [详细操作](docs/INSTALL.md#start-the-desktop-workspace)

勾选 **定位 TIFF 堆栈** 后，可在输入栏点 **按比例裁剪…**，选择居中保留 75%、50% 或 25% 的宽和高，也可自定义四条边的百分比。所有帧使用同一 XY 区域，文件夹模式按各 TIFF 的尺寸计算。结果目录保留裁剪后的 `raw-cropped.tif`，定位坐标以原图为基准。裁剪比例可随预设保存。
