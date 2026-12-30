# 企微日报

一个运行在 Windows 上的企业微信日报定时发送小工具：用 Tkinter 提供本地界面，在已登录的企业微信（WeCom）桌面客户端里，按预约时间把一份纯文本日报发送给指定联系人或群聊。

> 这不是企业微信官方项目。它通过模拟本人手动操作完成发送，不使用官方 API，也不绕过登录或安全验证。

## 下载与版本

最新发布见 [GitHub Releases](https://github.com/justnoobone/wecom-daily-report/releases)。

- `v1.0.0` 提供 Windows 单文件 exe：`WeComReport-v1.0.0.exe`。它由脱敏后的公开源码重新构建，**不包含界面模板或任何联系人数据**；下载后请把自备的 `anchors.npz`、`sections.npz` 放到 exe 同目录再运行。
- Release 页面里的 `Source code (zip)` / `Source code (tar.gz)` 是 GitHub 根据对应 tag 自动生成的源码包。
- 版本变更见 [CHANGELOG.md](CHANGELOG.md)，发版步骤见 [RELEASING.md](RELEASING.md)。

## 功能

- **绑定收件人**：按完整姓名或群名搜索，人工核对头像、部门、群人数和会话标题后绑定；支持一个群聊和一个联系人。
- **单次预约**：指定本地时间发送一次，每个任务绑定一个收件人；一次只允许存在一个待发任务。
- **随机等待**：在指定时间后随机延后若干秒或分钟，最多 24 小时，确认预约时一次性抽取具体启动时间。
- **草稿编辑**：在界面内编辑日报，或选择外部 TXT 文件；保存时保留原编码和换行风格。
- **发送前校验**：检查企微窗口、账号、会话标题、输入框为空、正文回读一致和发送按钮状态；不确定时停止，不自动补发。
- **预约记录**：在本地记录待发、已取消、已过期、已停止、待核实和已点击发送等状态。

## 重要提醒

- 仅建议用于**本人账号**向**你有权发送**的联系人或群聊发送工作日报，并遵守企业微信服务条款和所在单位规定。
- 只支持 Windows，依赖可交互的桌面会话。发送时要保持电脑开机、联网、解锁、未睡眠，并避免操作鼠标、键盘和剪贴板。
- 程序按界面截图模板和代码中的固定偏移识别企业微信，对客户端版本、深色主题、显示缩放和窗口布局敏感。客户端更新或更换主题、缩放后可能需要重新准备模板并调整代码，不保证适配所有版本。
- 自动发送存在失败或误发风险。程序在状态不确定时会停止，点击发送后不会自动重试；最终请以企业微信聊天记录为准。

## 仓库与 Release 不包含什么

为避免暴露个人、同事和公司信息，Git 仓库只包含源码、文档和合成测试代码；Release 中的 exe 也由这些公开源码构建，默认不打包模板。以下本地资源**没有上传**，并已写入 `.gitignore`：

- `anchors.npz`、`sections.npz`：本人企微窗口的界面截图模板，可能包含本人头像等信息。
- `personal.npz`、`target.npz`、`contact.npz`：测试群、联系人快照，包含真实头像、姓名、部门、群人数或聊天标题。
- `日报.txt`、其他自定义 TXT 草稿、`预约记录.db`、`文本设置.json`、`*.log`：草稿、发送记录、本地路径和调试日志。
- 原始本地构建的 `企微日报.exe`、`.build/`、`__pycache__/`、`*.spec` 和项目图标：原 exe 内嵌了个人截图，不会上传；Release 附件是另行构建的脱敏版本。

因此，无论从源码运行还是下载 Release 的 exe，都需要自备界面模板。

## 环境要求

- Windows 10/11，已登录企业微信 Windows 客户端并停留在消息页，建议使用深色主题。
- Python 3.12 及以上（受锁定的 numpy 版本限制；本次在 Windows + Python 3.14 上验证）。
- Python 依赖见 [requirements.txt](requirements.txt)：numpy、Pillow、opencv-python、pywin32。
- 默认在 `C:\Program Files (x86)\WXWork\WXWork.exe` 查找企业微信。如果安装位置不同，启动前设置环境变量 `WXWORK_EXE` 指向实际的 `WXWork.exe`；预约时该路径会随任务固化，到点执行不依赖环境变量继承。更改路径后请取消并重新预约。

## 快速开始（源码运行）

```powershell
git clone https://github.com/justnoobone/wecom-daily-report.git
cd wecom-daily-report

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 将自备的 anchors.npz、sections.npz 放到项目根目录，准备方法见下一节。

# 仅在非默认安装位置时需要（PowerShell）：
$env:WXWORK_EXE = 'C:\Program Files\WXWork\WXWork.exe'

.\.venv\Scripts\python.exe app.pyw
```

首次运行会在程序目录自动创建 `日报.txt` 和 `预约记录.db`。没有 `personal.npz` 时，界面仍可启动，但收件人列表为空；请点击「搜索并绑定」添加联系人或群聊。

## 准备本地界面模板

模板是直接从你本人已登录的企业微信窗口中截取的局部 RGB 图像。仓库不包含采集脚本，也不提供现成模板；需要按下面的键名和数组形状自行截图，并用 `numpy.savez_compressed` 保存为 `.npz`。数组为 `uint8` 的 `(高, 宽, 3)` RGB 图像，不要保存为 pickle。

**必需文件**

| 文件 | 键 | 数组形状（高, 宽, 3） | 用途 |
| --- | --- | --- | --- |
| `anchors.npz` | `account` | `(31, 31, 3)` | 消息页左上角账号/头像区域 |
| `anchors.npz` | `search` | `(26, 69, 3)` | 搜索框 |
| `anchors.npz` | `menu` | `(29, 180, 3)` | 全局搜索菜单 |
| `anchors.npz` | `category` | `(23, 40, 3)` | 搜索结果中的“群聊”分组标题 |
| `anchors.npz` | `tools` | `(28, 196, 3)` | 聊天输入框上方的工具栏 |
| `anchors.npz` | `disabled` | `(26, 52, 3)` | 空输入框时禁用的发送按钮 |
| `sections.npz` | `contact` | `(23, 52, 3)` | 搜索结果中的“联系人”分组标题 |

**可选文件**

- `personal.npz`：希望启动时预置一个默认测试群时放置到项目根目录（打包后为 exe 所在目录）。包含 `name`（字符串）、`kind`（`群聊` 或 `联系人`，缺省为 `群聊`）、`title`（会话标题区域截图）和 `row`（搜索或最近会话中的姓名/头像行截图）。`title`、`row` 的尺寸需与客户端布局一致；可把绑定后生成的 `target.npz` 复制为 `personal.npz`，再修改 `name`。不放该文件时，在界面里搜索并绑定收件人即可。
- `target.npz`、`contact.npz`：不用手动准备，分别由界面里的群聊/联系人绑定流程生成。

截图需要与代码针对的客户端版本、深色主题和显示缩放一致。若你的界面布局不同，除了重新截图，还可能需要调整 [wecom.py](wecom.py) 中的固定偏移、行高和匹配阈值；这些不是通用配置项。模板含账号头像和联系人信息，**只保存在本机，不要提交到 Git**。

## 使用流程

1. 打开「搜索并绑定」，输入完整姓名或群名，按头像、部门、群人数和会话标题确认收件人，再点「确认绑定」。可用「检查会话」验证定位且不发送消息。
2. 在「日报正文」中编辑内容，或选择其他 TXT 文件；「保存草稿」只写文件，不触发发送。
3. 设置发送时间和随机等待，点击「预约发送」并核对确认框。预约会固定收件人、正文和启动时间；改稿或改时间前先取消原预约。
4. 到点后程序会打开企微、核对收件人和输入框、写入正文并回读确认，再点击发送。结果可在「预约记录」查看。

完整操作说明和异常状态解释见 [使用说明.txt](使用说明.txt)，程序内「使用说明」按钮展示的也是这份文件。

## 测试

测试不需要真实的企业微信、界面模板或网络，也不会发送真实消息；收件人快照和界面模板均在测试运行时用合成的 `npz` 数据生成。

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_report.py
```

测试覆盖预约时间与随机等待、快照与幂等发送、取消/过期/异常状态、草稿持久化、输入校验和焦点/鼠标变化时的停止逻辑。

## 构建单文件 exe

构建不需要先准备模板，脚本会生成不含模板的单文件 exe：

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

- 生成 `企微日报.exe`（文件属性版本 `1.0.0`，无自定义图标）以及被 `.gitignore` 忽略的 `.build/`、`.spec`。
- 脚本会优先使用项目目录下的 `.venv\Scripts\python.exe`，没有虚拟环境时回退到 PATH 中的 `python`。
- 运行生成的 exe 时，把 `anchors.npz`、`sections.npz` 放在 exe 同目录。如果要把模板打进 exe 内部，需要自行在 `build.ps1` 里添加 `--add-data`；这种 exe 会含界面截图，不能公开分发。
- 发布新版本前，请同步更新 `version_info.txt`、`CHANGELOG.md` 和 Git tag，详见 [RELEASING.md](RELEASING.md)。

## 项目结构

```text
app.pyw             Tkinter 界面、草稿编辑和预约交互
wecom.py            企业微信窗口定位、截图匹配、输入校验与发送
schedule_report.py  SQLite 预约状态机和 Windows 单次计划任务
drafts.py           TXT 草稿的编码、换行处理与原子写入
test_report.py      单元测试（合成界面与收件人数据）
build.ps1           PyInstaller 单文件构建脚本
使用说明.txt         程序内置帮助文本
requirements.txt    Python 运行时依赖
version_info.txt    exe 文件属性中的版本资源（当前 1.0.0）
CHANGELOG.md        版本变更记录
RELEASING.md        手工发版步骤
```

## 安全与隐私

- 日报正文默认保存在程序目录的 `日报.txt`，预约记录、收件人快照和界面模板也保存在程序目录；若主动选择外部 TXT，草稿会写入所选文件。仓库代码不包含遥测、埋点或向第三方服务器上传草稿/联系人的逻辑。
- `.gitignore` 默认排除所有 `*.txt`（仅保留 `requirements.txt`、`使用说明.txt` 和 `version_info.txt`）、`*.npz`、`*.db*`、`*.lnk`、日志与构建产物；但它只对未跟踪文件生效，如果手动强制添加过这些文件，需要自行清理 Git 历史。
- Release 中的 exe 不包含界面模板、联系人快照或草稿；请不要把带本机模板的 exe 作为 Release 附件上传。
- 发送前不要把“已点击发送”当作绝对成功：请以聊天记录为准。出现「已停止」或「待核实」时，先人工检查聊天记录和草稿，再决定是否重新预约。
- 公开分享日志、截图或问题复现材料前，请先遮盖姓名、头像、部门、群名、客户/项目名和本机路径。

## 已知限制

- 仅支持 Windows 桌面客户端和交互式桌面会话；不使用官方 API。
- 一次只能预约一个收件人、发送一份不超过 4000 字符的纯文本日报。
- 不包含界面模板采集工具；客户端界面变化后需要自行重新校准。
- 具体企业微信客户端版本未固定适配，模板和界面布局必须匹配；损坏或缺失的本地模板/收件人快照需要删除后重新准备。
- 未适配浅色主题、其他显示缩放、多显示器布局或移动端。

## 许可证

[MIT](LICENSE) © 2026 justnoobone
