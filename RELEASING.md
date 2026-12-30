# 发版与手动发布

本文说明仓库首页右侧的 Releases 模块是怎么来的、v1.0.0 如何发布，以及之后如何手动发布新版本。下面的命令默认在仓库根目录的 PowerShell 中执行。

## 原理

GitHub Releases 由三部分组成：

1. **Git tag**（例如 `v1.0.0`）：指向某个提交，确定源码版本。
2. **Release 记录**：标题、更新说明、是否预发布、哪个版本是 Latest。
3. **Assets**：附加的可执行文件、校验和等。GitHub 还会为 tag 自动生成 `Source code (zip)` 和 `Source code (tar.gz)`。

仓库首页右侧的 `Releases` 框是 GitHub 自带功能，不需要写任何前端代码：只要仓库有已发布的 Release，它就会显示最新版本号、`Latest` 徽标、发布时间和发布数量。`Latest` 由 GitHub 自动标记为最近发布且未勾选 prerelease 的版本，不需要手动设置徽标。

## v1.0.0 的发布方式

1. 把源码、README、许可证和测试提交到公开仓库，并确认没有带入本地模板、联系人快照、草稿、日志、数据库或构建产物。
2. 在 `version_info.txt` 写入 `1.0.0`，通过默认 `build.ps1` 构建不含模板的 `企微日报.exe`，另存为发布附件 `WeComReport-v1.0.0.exe`。
3. 提交源码并创建、推送 `v1.0.0` tag。
4. 通过 GitHub API 创建公开 Release（草稿状态为关闭、非预发布），上传 exe 并核对 SHA-256。

Release 记录和附件不在 Git 历史里；它们挂在 tag 上。以后打新 tag、发新 Release 时，首页的 Releases 框会自动更新。

## 发新版本的手工步骤

以下以 `1.0.1` 为例，实际操作时替换成新版本号。

### 1. 更新版本号与说明

- 修改 [version_info.txt](version_info.txt) 中的版本字段：
  - `filevers`、`prodvers`：例如 `(1, 0, 1, 0)`；
  - `FileVersion`、`ProductVersion`：例如 `'1.0.1'`。
- 在 [CHANGELOG.md](CHANGELOG.md) 顶部增加新版本条目和日期。
- 更新 [README.md](README.md) 中“下载与版本”的附件名和版本号。
- 确认没有把任何本地模板、数据库或 exe 加入 Git（见文末检查清单）。

### 2. 构建并验证 exe

首次构建时安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller==6.22.3
```

然后构建：

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
(Get-Item .\企微日报.exe).VersionInfo | Select-Object FileVersion,ProductVersion
```

确认版本属性为 `1.0.1` / `1.0.1`。把自备的 `anchors.npz`、`sections.npz` 临时放到 exe 同目录，启动并做一次不发送的“搜索并绑定 → 取消”或“检查会话”，确认程序可用。

把成品复制到仓库外并计算校验值：

```powershell
New-Item -ItemType Directory -Force ..\release | Out-Null
Copy-Item .\企微日报.exe ..\release\WeComReport-v1.0.1.exe
Get-FileHash ..\release\WeComReport-v1.0.1.exe -Algorithm SHA256
```

发布用的 exe 必须由默认 `build.ps1` 构建。该脚本只打包 `使用说明.txt`，**不会打包** `anchors.npz`、`sections.npz`、`personal.npz` 等本地数据；不要为了图省事添加 `--add-data` 把模板打进发布附件。

### 3. 提交并打标签

```powershell
git status --short
git add version_info.txt CHANGELOG.md README.md
git commit -m "chore(release): v1.0.1"
git tag -a v1.0.1 -m "v1.0.1"
git push origin main
git push origin v1.0.1
```

也可以只推分支，然后在 GitHub 网页创建 Release 时新建 tag；不过先把 tag 推到正确提交更直观，也方便别人直接 checkout。

### 4. 在 GitHub 网页发布 Release

1. 打开仓库首页，点击右侧 `Releases`；或直接打开 `https://github.com/justnoobone/wecom-daily-report/releases`。
2. 点击 **Draft a new release**（也可以直接访问 `/releases/new`）。
3. 在 **Choose a tag** 中选择刚推送的 `v1.0.1`。
4. **Release title** 填 `v1.0.1`（和 tag 保持一致）。
5. 在说明框中写更新内容：主要变更、升级注意事项、使用前提和校验值。至少注明“exe 不含界面模板，运行前请把自备模板放到 exe 同目录”。
6. 把 `WeComReport-v1.0.1.exe` 拖进 **Attach binaries by dropping them here or selecting them** 区域，等上传进度完成。可以额外上传 `SHA256SUMS.txt`，也可以只把 SHA-256 写在说明里。
7. 普通正式版不要勾选 **Set as a pre-release**；正常情况下保持 **Set as the latest release** 的默认选择。
8. 先点 **Save draft** 可以预览；确认无误后点 **Publish release**。

发布后回到仓库首页，右侧 `Releases` 框会出现 `v1.0.1` 和绿色的 `Latest` 标记。点进 Release 下载附件，核对哈希与本地一致：

```powershell
Get-FileHash .\WeComReport-v1.0.1.exe -Algorithm SHA256
```

### 5. 可选：使用 GitHub CLI

如果本机安装了 `gh`（可用 `winget install --id GitHub.cli` 安装，再运行 `gh auth login`），可以不用网页：

```powershell
gh release create v1.0.1 ..\release\WeComReport-v1.0.1.exe `
  --title "v1.0.1" `
  --notes-file ..\release\notes-v1.0.1.md `
  --latest
```

`notes-v1.0.1.md` 是提前写好的 Release 说明文件。tag 已存在时 `gh` 会挂到这个 tag 上；不指定 `--latest` 时，GitHub 会按发布时间自动选择最新版本。本仓库当前的手工发版不依赖 `gh`。

## 发布后修改或回滚

- 只改说明：在 Release 页面点编辑后保存即可。
- 传错附件：编辑 Release，删除错误资产后重新上传。
- 只是预发布：勾选预发布或保存为草稿；草稿不会出现在公开 Releases 列表中。
- 如果发现自己把模板、联系人截图、草稿或其他敏感内容传到了 Release 或 Git：立即删除对应 Release/资产，并清理 Git 历史；仅仅覆盖文件或删除提交不能让已经公开的内容失效。之后轮换可能受影响的凭据。

## 发布前检查清单

- [ ] `git status --short` 里没有待提交的 `*.npz`、`*.db`、`*.txt`（保留的三份文件除外）、`*.log`、`*.exe`、`*.ico`、`*.lnk`。
- [ ] `git ls-files` 中没有上述本地文件；没有 `文本设置.json`。
- [ ] `version_info.txt`、`CHANGELOG.md`、README 的版本号一致。
- [ ] 单元测试通过：`.\.venv\Scripts\python.exe -m unittest -v test_report.py`。
- [ ] 发布 exe 由默认 `build.ps1` 构建，文件属性版本正确，且未打包界面模板。
- [ ] 发布说明写清了“需自备模板”、使用前提和 SHA-256。
- [ ] 上传完成后下载校验，仓库首页 Releases 框显示新版本和 `Latest`。
